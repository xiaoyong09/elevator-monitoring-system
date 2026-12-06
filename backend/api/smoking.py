"""Independent smoking observations and configuration; no safety-signal injection."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..core.smoking_detector import SmokingSettings
from ..runtime_context import get_runtime_optional
from ..services.auth_service import require_write_access
from ..services.audit_service import append_audit_event

router = APIRouter(prefix='/api/elevators/{identifier}/smoking', tags=['疑似吸烟提示'])


def service(request, identifier):
    runtime = get_runtime_optional(request)
    elevators = runtime.elevator_service if runtime else None
    elevator = elevators.get_elevator(identifier) if elevators else None
    if not elevator:
        raise HTTPException(404, '设备不存在')
    return runtime, elevator, elevators.smoking


@router.get('')
def status(identifier: str, request: Request):
    _, _, smoking = service(request, identifier)
    return smoking.status(identifier)


@router.put('/settings', dependencies=[Depends(require_write_access)])
def configure(identifier: str, body: SmokingSettings, request: Request):
    runtime, elevator, smoking = service(request, identifier)
    try:
        result = smoking.configure(identifier, body)
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    append_audit_event(runtime.system_config, request=request, action='smoking.configure',
        resource_type='elevator', resource_id=identifier, resource_name=elevator.name,
        details=dict(mode=body.mode, field_validated=body.field_validated))
    return result


@router.get('/events')
def events(identifier: str, request: Request):
    _, _, smoking = service(request, identifier)
    return dict(items=smoking.events(identifier), simulated=False, safety_alarm=False)


@router.get('/events/{event_id}/image')
def image(identifier: str, event_id: str, request: Request):
    _, _, smoking = service(request, identifier)
    path = smoking.image_path(identifier, event_id)
    if path is None:
        raise HTTPException(404, '该事件无可用原图或已按保留策略清理')
    return FileResponse(path, media_type='image/jpeg', headers={'Cache-Control': 'no-store'})


class Feedback(BaseModel):
    verdict: Literal['true_positive', 'false_positive', 'uncertain']
    note: str = Field(default='', max_length=1000)


@router.post('/events/{event_id}/feedback', dependencies=[Depends(require_write_access)])
def feedback(identifier: str, event_id: str, body: Feedback, request: Request):
    runtime, elevator, smoking = service(request, identifier)
    try:
        event = smoking.feedback(identifier, event_id, body.verdict, body.note)
    except KeyError:
        raise HTTPException(404, '事件不存在或已清理')
    append_audit_event(runtime.system_config, request=request, action='smoking.feedback',
        resource_type='elevator', resource_id=identifier, resource_name=elevator.name,
        details=dict(event_id=event_id, verdict=body.verdict))
    return event
