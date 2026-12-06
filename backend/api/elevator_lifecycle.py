"""Elevator lifecycle management API routes."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ..runtime_context import get_runtime_optional, set_runtime_component
from ..services.audit_service import append_audit_event
from ..services.auth_service import require_write_access


router = APIRouter(prefix="/api/elevator-lifecycle", tags=["电梯生命周期"])


def set_elevator_lifecycle_service(service):
    set_runtime_component("elevator_lifecycle_service", service)


def get_elevator_lifecycle_service(request: Request = None):
    runtime = get_runtime_optional(request)
    if runtime and getattr(runtime, "elevator_lifecycle_service", None) is not None:
        return runtime.elevator_lifecycle_service
    return None


def _require_service(service):
    if not service:
        raise HTTPException(status_code=500, detail="service_not_initialized")
    return service


def _get_system_config(request: Request):
    runtime = get_runtime_optional(request)
    return runtime.system_config if runtime else None


def _translate_service_error(exc: Exception):
    detail = str(exc)
    if detail in {"elevator_not_found", "event_not_found"}:
        raise HTTPException(status_code=404, detail=detail)
    raise HTTPException(status_code=400, detail=detail)


class LifecycleEventRequest(BaseModel):
    elevator_id: str = Field(..., description="电梯 ID")
    stage: str = Field(..., description="生命周期阶段")
    title: str = Field(..., description="记录标题")
    status: str = Field(default="pending", description="处理状态")
    occurred_at: Optional[str] = None
    due_at: Optional[str] = None
    completed_at: Optional[str] = None
    responsible_party: str = ""
    vendor: str = ""
    certificate_no: str = ""
    notes: str = ""
    attachments: List[str] = Field(default_factory=list)


class LifecycleEventUpdateRequest(BaseModel):
    elevator_id: Optional[str] = None
    stage: Optional[str] = None
    title: Optional[str] = None
    status: Optional[str] = None
    occurred_at: Optional[str] = None
    due_at: Optional[str] = None
    completed_at: Optional[str] = None
    responsible_party: Optional[str] = None
    vendor: Optional[str] = None
    certificate_no: Optional[str] = None
    notes: Optional[str] = None
    attachments: Optional[List[str]] = None


@router.get("")
async def list_elevator_lifecycle(
    stage: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    due_state: Optional[str] = Query(None),
    keyword: Optional[str] = Query(None),
    service=Depends(get_elevator_lifecycle_service),
):
    service = _require_service(service)
    return service.get_overview({
        "stage": stage,
        "status": status,
        "due_state": due_state,
        "keyword": keyword,
    })


@router.get("/{elevator_id}")
async def get_elevator_lifecycle_detail(
    elevator_id: str,
    service=Depends(get_elevator_lifecycle_service),
):
    service = _require_service(service)
    try:
        return service.get_elevator_detail(elevator_id)
    except LookupError as exc:
        _translate_service_error(exc)


@router.post("/events")
async def create_lifecycle_event(
    req: LifecycleEventRequest,
    request: Request,
    service=Depends(get_elevator_lifecycle_service),
    _: None = Depends(require_write_access),
):
    service = _require_service(service)
    try:
        event = service.create_event(req.model_dump())
    except (LookupError, ValueError) as exc:
        _translate_service_error(exc)

    append_audit_event(
        _get_system_config(request),
        request=request,
        action="elevator_lifecycle.create",
        resource_type="elevator_lifecycle",
        resource_id=event.id,
        resource_name=event.title,
        details=service.clone_event_payload_for_audit(event),
    )
    return service.serialize_event(event)


@router.put("/events/{event_id}")
async def update_lifecycle_event(
    event_id: str,
    req: LifecycleEventUpdateRequest,
    request: Request,
    service=Depends(get_elevator_lifecycle_service),
    _: None = Depends(require_write_access),
):
    service = _require_service(service)
    try:
        event = service.update_event(
            event_id,
            req.model_dump(exclude_unset=True),
        )
    except (LookupError, ValueError) as exc:
        _translate_service_error(exc)

    append_audit_event(
        _get_system_config(request),
        request=request,
        action="elevator_lifecycle.update",
        resource_type="elevator_lifecycle",
        resource_id=event.id,
        resource_name=event.title,
        details=service.clone_event_payload_for_audit(event),
    )
    return service.serialize_event(event)


@router.delete("/events/{event_id}")
async def delete_lifecycle_event(
    event_id: str,
    request: Request,
    service=Depends(get_elevator_lifecycle_service),
    _: None = Depends(require_write_access),
):
    service = _require_service(service)
    try:
        event = service.delete_event(event_id)
    except LookupError as exc:
        _translate_service_error(exc)

    append_audit_event(
        _get_system_config(request),
        request=request,
        action="elevator_lifecycle.delete",
        resource_type="elevator_lifecycle",
        resource_id=event.id,
        resource_name=event.title,
        details=service.clone_event_payload_for_audit(event),
    )
    return {"message": "生命周期记录已删除", "event_id": event.id}
