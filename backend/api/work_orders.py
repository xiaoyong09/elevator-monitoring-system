from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from ..runtime_context import get_runtime_optional, set_runtime_component
from ..services.auth_service import require_write_access


router = APIRouter(prefix="/api/work-orders", tags=["work_orders"])


def set_work_order_service(service):
    set_runtime_component("work_order_service", service)


def get_work_order_service(request: Request = None):
    runtime = get_runtime_optional(request)
    if runtime and runtime.work_order_service is not None:
        return runtime.work_order_service
    runtime_service = getattr(getattr(runtime, "elevator_service", None), "work_order_service", None)
    if runtime_service is not None:
        return runtime_service
    return None


def _require_work_order_service(service):
    if not service:
        raise HTTPException(status_code=500, detail="service_not_initialized")
    return service


class WorkOrderResponse(BaseModel):
    id: str
    alarm_id: str
    elevator_id: str
    elevator_name: str
    work_order_type: str
    status: str
    assignee_id: str
    assignee_name: str
    wechat_openid: str
    message_status: str
    message_error: str
    message_id: str
    snapshot_path: str
    notes: str
    created_at: Optional[str]
    updated_at: Optional[str]
    resolved_at: Optional[str]
    last_reminded_at: Optional[str]
    reminder_count: int
    timeline: List[dict]
    timeout_minutes: int
    timeout_due_at: Optional[str]
    is_overdue: bool


class WorkOrderAssignRequest(BaseModel):
    assignee_id: str
    notify: bool = True
    note: str = ""
    operator_name: str = ""


class WorkOrderStatusRequest(BaseModel):
    status: str
    note: str = ""
    operator_name: str = ""


class WorkOrderNoteRequest(BaseModel):
    note: str
    operator_name: str = ""


class WorkOrderRemindRequest(BaseModel):
    note: str = ""
    operator_name: str = ""


@router.get("", response_model=List[WorkOrderResponse])
async def list_work_orders(
    alarm_id: Optional[str] = Query(None),
    elevator_id: Optional[str] = Query(None),
    assignee_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    date_field: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    service=Depends(get_work_order_service),
):
    service = _require_work_order_service(service)
    return [
        service.serialize_work_order(item)
        for item in service.get_work_orders(
            alarm_id=alarm_id,
            elevator_id=elevator_id,
            assignee_id=assignee_id,
            status=status,
            date_field=date_field,
            start_date=start_date,
            end_date=end_date,
        )
    ]


@router.get("/{work_order_id}", response_model=WorkOrderResponse)
async def get_work_order(work_order_id: str, service=Depends(get_work_order_service)):
    service = _require_work_order_service(service)
    work_order = service.get_work_order(work_order_id)
    if not work_order:
        raise HTTPException(status_code=404, detail="work_order_not_found")
    return service.serialize_work_order(work_order)


@router.post("/{work_order_id}/assign", response_model=WorkOrderResponse)
async def assign_work_order(
    work_order_id: str,
    req: WorkOrderAssignRequest,
    request: Request,
    service=Depends(get_work_order_service),
    _: None = Depends(require_write_access),
):
    service = _require_work_order_service(service)
    try:
        work_order = service.assign_work_order(
            work_order_id,
            assignee_id=req.assignee_id,
            notify=req.notify,
            note=req.note,
            operator_name=req.operator_name,
            request=request,
        )
    except LookupError as exc:
        detail = str(exc)
        status_code = 404 if detail in {"work_order_not_found", "assignee_not_found"} else 400
        raise HTTPException(status_code=status_code, detail=detail)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return service.serialize_work_order(work_order)


@router.post("/{work_order_id}/status", response_model=WorkOrderResponse)
async def update_work_order_status(
    work_order_id: str,
    req: WorkOrderStatusRequest,
    request: Request,
    service=Depends(get_work_order_service),
    _: None = Depends(require_write_access),
):
    service = _require_work_order_service(service)
    try:
        work_order = service.transition_work_order(
            work_order_id,
            status=req.status,
            note=req.note,
            operator_name=req.operator_name,
            request=request,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="work_order_not_found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return service.serialize_work_order(work_order)


@router.post("/{work_order_id}/notes", response_model=WorkOrderResponse)
async def add_work_order_note(
    work_order_id: str,
    req: WorkOrderNoteRequest,
    request: Request,
    service=Depends(get_work_order_service),
    _: None = Depends(require_write_access),
):
    service = _require_work_order_service(service)
    try:
        work_order = service.add_note(
            work_order_id,
            note=req.note,
            operator_name=req.operator_name,
            request=request,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="work_order_not_found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return service.serialize_work_order(work_order)


@router.post("/{work_order_id}/remind", response_model=WorkOrderResponse)
async def remind_work_order(
    work_order_id: str,
    req: WorkOrderRemindRequest,
    request: Request,
    service=Depends(get_work_order_service),
    _: None = Depends(require_write_access),
):
    service = _require_work_order_service(service)
    try:
        work_order = service.remind_work_order(
            work_order_id,
            note=req.note,
            operator_name=req.operator_name,
            request=request,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="work_order_not_found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return service.serialize_work_order(work_order)
