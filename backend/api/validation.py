from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from .alarms import get_alarm_service
from ..runtime_context import get_runtime_optional
from ..services.auth_service import require_write_access
from ..services.replay_evaluation_service import ReplayEvaluationService
from ..services.validation_workbench_service import ValidationWorkbenchService


router = APIRouter(prefix="/api/validation", tags=["验证工作台"])


def _validation_root(request: Request) -> Path:
    runtime = get_runtime_optional(request)
    if runtime and runtime.runtime_root is not None:
        return Path(runtime.runtime_root) / "data" / "validation"
    return Path(__file__).resolve().parents[2] / "data" / "validation"


class AlarmFeedbackRequest(BaseModel):
    expected: bool
    reviewer: str = ""
    notes: str = ""
    manifest_name: str = "field-feedback"


class ReplayRequest(BaseModel):
    elevator_id: str
    manifest_name: str = "field-feedback"


def get_validation_service(request: Request) -> ValidationWorkbenchService:
    return ValidationWorkbenchService(_validation_root(request))


def get_replay_service(request: Request) -> ReplayEvaluationService:
    return ReplayEvaluationService(_validation_root(request))


def _handle_value_error(exc: ValueError):
    raise HTTPException(status_code=400, detail=str(exc)) from exc


def _require_alarm_service(service):
    if not service:
        raise HTTPException(status_code=500, detail="alarm service is not initialized")
    return service


def _download_header(filename: str) -> dict[str, str]:
    return {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"}


@router.get("/manifests")
async def list_validation_manifests(service: ValidationWorkbenchService = Depends(get_validation_service)):
    return service.list_manifests()


@router.get("/manifests/{manifest_name:path}/export")
async def export_validation_manifest(
    manifest_name: str,
    service: ValidationWorkbenchService = Depends(get_validation_service),
):
    try:
        return service.export_manifest(manifest_name)
    except ValueError as exc:
        _handle_value_error(exc)


@router.post("/feedback/alarms/{alarm_id}")
async def record_alarm_feedback(
    alarm_id: str,
    req: AlarmFeedbackRequest,
    service: ValidationWorkbenchService = Depends(get_validation_service),
    alarm_service=Depends(get_alarm_service),
    _: None = Depends(require_write_access),
):
    alarm_service = _require_alarm_service(alarm_service)
    alarm = alarm_service.get_alarm(alarm_id)
    if not alarm:
        raise HTTPException(status_code=404, detail="alarm not found")
    try:
        return service.record_alarm_feedback(
            req.manifest_name,
            alarm,
            expected=req.expected,
            reviewer=req.reviewer,
            notes=req.notes,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@router.post("/replay")
async def submit_replay_evaluation(
    req: ReplayRequest,
    request: Request,
    service: ValidationWorkbenchService = Depends(get_validation_service),
    _: None = Depends(require_write_access),
):
    runtime = get_runtime_optional(request)
    elevator_service = getattr(runtime, "elevator_service", None) if runtime else None
    elevator = elevator_service.get_elevator(req.elevator_id) if elevator_service else None
    if elevator is None:
        raise HTTPException(status_code=404, detail="elevator_not_found")
    manifest = service.get_manifest(req.manifest_name)["manifest"]
    return get_replay_service(request).submit(
        elevator=elevator,
        manifest_name=req.manifest_name,
        samples=manifest.get("samples", []),
    )


@router.get("/feedback/quality/{elevator_id}")
async def get_elevator_feedback_quality(
    elevator_id: str,
    service: ValidationWorkbenchService = Depends(get_validation_service),
):
    return service.get_elevator_feedback_quality("field-feedback", elevator_id)


@router.get("/replay/{task_id}")
async def get_replay_evaluation(task_id: str, request: Request):
    task = get_replay_service(request).get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="replay_task_not_found")
    return task


@router.post("/manifests/{manifest_name:path}/summary")
async def summarize_validation_manifest(
    manifest_name: str,
    manifest: dict[str, Any] | None = None,
    service: ValidationWorkbenchService = Depends(get_validation_service),
):
    try:
        return service.summarize(manifest_name, manifest=manifest)
    except ValueError as exc:
        _handle_value_error(exc)


@router.post("/manifests/{manifest_name}/samples/from-alarm/{alarm_id}")
async def append_validation_sample_from_alarm(
    manifest_name: str,
    alarm_id: str,
    service: ValidationWorkbenchService = Depends(get_validation_service),
    alarm_service=Depends(get_alarm_service),
    _: None = Depends(require_write_access),
):
    alarm_service = _require_alarm_service(alarm_service)
    alarm = alarm_service.get_alarm(alarm_id)
    if not alarm:
        raise HTTPException(status_code=404, detail="alarm not found")

    try:
        return service.append_alarm_sample(manifest_name, alarm)
    except ValueError as exc:
        _handle_value_error(exc)


@router.get("/manifests/{manifest_name}/report.md")
async def export_validation_markdown_report(
    manifest_name: str,
    service: ValidationWorkbenchService = Depends(get_validation_service),
):
    try:
        report = service.export_markdown_report(manifest_name)
    except ValueError as exc:
        _handle_value_error(exc)

    headers = _download_header(f"{manifest_name}-验收报告.md")
    return Response(content=report, media_type="text/markdown", headers=headers)


@router.get("/manifests/{manifest_name}/acceptance-package.zip")
async def export_validation_acceptance_package(
    manifest_name: str,
    service: ValidationWorkbenchService = Depends(get_validation_service),
):
    try:
        package = service.export_acceptance_package(manifest_name)
    except ValueError as exc:
        _handle_value_error(exc)

    headers = _download_header(f"{manifest_name}-验收包.zip")
    return Response(content=package, media_type="application/zip", headers=headers)


@router.get("/manifests/{manifest_name:path}")
async def get_validation_manifest(
    manifest_name: str,
    service: ValidationWorkbenchService = Depends(get_validation_service),
):
    try:
        return service.get_manifest(manifest_name)
    except ValueError as exc:
        _handle_value_error(exc)


@router.put("/manifests/{manifest_name:path}")
async def save_validation_manifest(
    manifest_name: str,
    manifest: dict[str, Any],
    service: ValidationWorkbenchService = Depends(get_validation_service),
    _: None = Depends(require_write_access),
):
    try:
        return service.save_manifest(manifest_name, manifest)
    except ValueError as exc:
        _handle_value_error(exc)
