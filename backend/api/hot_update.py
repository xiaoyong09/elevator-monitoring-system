"""
Hot-update and field profile backup/restore API endpoints.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from ..runtime_context import get_runtime_optional
from ..services.audit_service import append_audit_event
from ..services.auth_service import require_write_access
from ..services.hot_update_service import HotUpdateService


router = APIRouter(prefix="/api/system", tags=["热更新与现场备份"])

_REPO_ROOT = Path(__file__).resolve().parents[2]


class RollbackRequest(BaseModel):
    target_version: Optional[str] = None


def _resolve_runtime_paths(request: Request) -> tuple[Path, Path, Path]:
    runtime = get_runtime_optional(request)
    runtime_root = (
        Path(runtime.runtime_root)
        if runtime and getattr(runtime, "runtime_root", None)
        else Path(os.environ.get("ELEVATOR_MONITOR_RUNTIME_ROOT", str(_REPO_ROOT)))
    ).resolve()
    bundled_dist = (
        Path(runtime.frontend_dist)
        if runtime and getattr(runtime, "frontend_dist", None)
        else Path(os.environ.get("ELEVATOR_MONITOR_FRONTEND_DIST", str(_REPO_ROOT / "frontend" / "dist")))
    ).resolve()
    config_path = (
        Path(runtime.config_path)
        if runtime and getattr(runtime, "config_path", None)
        else Path(os.environ.get("ELEVATOR_MONITOR_CONFIG_PATH", str(runtime_root / "config" / "system.json")))
    ).resolve()
    return runtime_root, bundled_dist, config_path


def _get_hot_update_service(request: Request) -> HotUpdateService:
    app = getattr(request, "app", None)
    runtime_root, bundled_dist, config_path = _resolve_runtime_paths(request)
    existing = getattr(getattr(app, "state", None), "hot_update_service", None)
    if (
        existing is not None
        and existing.runtime_root == runtime_root
        and existing.bundled_frontend_dist == bundled_dist
        and existing.config_path == config_path
    ):
        return existing

    service = HotUpdateService(
        runtime_root=runtime_root,
        bundled_frontend_dist=bundled_dist,
        config_path=config_path,
    )
    if app is not None and hasattr(app, "state"):
        app.state.hot_update_service = service
    return service


def _get_runtime_components(request: Request):
    runtime = get_runtime_optional(request)
    db_service = getattr(runtime, "db_service", None) if runtime else None
    system_config = getattr(runtime, "system_config", None) if runtime else None
    elevator_service = getattr(runtime, "elevator_service", None) if runtime else None
    return db_service, system_config, elevator_service


def _safe_audit(system_config, request: Request, action: str, details: dict) -> None:
    if system_config is None:
        return
    try:
        append_audit_event(
            system_config,
            request=request,
            action=action,
            resource_type="system",
            resource_id="hot_update",
            resource_name="系统热更新与配置备份",
            details=details,
        )
    except Exception:
        pass


@router.get("/hot-update/status")
async def get_hot_update_status(request: Request):
    service = _get_hot_update_service(request)
    return service.get_status()


@router.post("/hot-update/frontend", dependencies=[Depends(require_write_access)])
async def apply_frontend_hot_update(
    request: Request,
    filename: str = Query(default="frontend-patch.zip"),
    expected_sha256: str = Query(default=""),
):
    service = _get_hot_update_service(request)
    zip_bytes = await request.body()
    try:
        result = service.apply_frontend_patch(
            zip_bytes,
            filename=filename,
            expected_sha256=expected_sha256,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    _, system_config, _ = _get_runtime_components(request)
    _safe_audit(
        system_config,
        request,
        "hot_update.frontend_apply",
        {
            "applied_version": result.get("applied_version"),
            "sha256": result.get("sha256"),
            "file_count": result.get("file_count"),
        },
    )
    return result


@router.post("/hot-update/frontend/rollback", dependencies=[Depends(require_write_access)])
async def rollback_frontend_hot_update(request: Request, body: Optional[RollbackRequest] = None):
    service = _get_hot_update_service(request)
    target_version = body.target_version if body else None
    try:
        result = service.rollback_frontend_patch(target_version=target_version)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    _, system_config, _ = _get_runtime_components(request)
    _safe_audit(
        system_config,
        request,
        "hot_update.frontend_rollback",
        {
            "mode": result.get("mode"),
            "restored_version": result.get("restored_version"),
        },
    )
    return result


@router.get("/field-profile/export")
async def export_field_profile(
    request: Request,
    include_secrets: bool = Query(default=False),
):
    if include_secrets:
        require_write_access(request=request, x_operator_token=request.headers.get("x-operator-token"))

    service = _get_hot_update_service(request)
    db_service, system_config, _ = _get_runtime_components(request)
    if db_service is None:
        raise HTTPException(status_code=503, detail="数据库服务未就绪")

    return service.export_field_profile(
        db_service,
        system_config,
        include_secrets=include_secrets,
        release=os.environ.get("ELEVATOR_MONITOR_RELEASE", "source"),
    )


@router.post("/field-profile/import", dependencies=[Depends(require_write_access)])
async def import_field_profile(request: Request):
    service = _get_hot_update_service(request)
    db_service, system_config, elevator_service = _get_runtime_components(request)
    if db_service is None:
        raise HTTPException(status_code=503, detail="数据库服务未就绪")

    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="无效的 JSON 配置文件") from exc

    try:
        result = service.import_field_profile(
            payload,
            db_service,
            system_config,
            elevator_service=elevator_service,
            release=os.environ.get("ELEVATOR_MONITOR_RELEASE", "source"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    _safe_audit(
        system_config,
        request,
        "field_profile.import",
        {
            "imported_elevators": result.get("imported_elevators"),
            "imported_rois": result.get("imported_rois"),
            "imported_assignees": result.get("imported_assignees"),
        },
    )
    return result
