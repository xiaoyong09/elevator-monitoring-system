"""Authenticated isolated voice rehearsals. No scene/safety-state injection."""
import threading
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from ..runtime_context import get_runtime_optional
from ..services.auth_service import require_write_access
from ..services.voice_lab_service import VoiceLabService

router = APIRouter(prefix='/api/voice-lab', tags=['voice-lab'], dependencies=[Depends(require_write_access)])
_creation_lock = threading.Lock()


class SessionRequest(BaseModel):
    elevator_id: str = Field(min_length=1, max_length=128)
    target: Literal['camera_speaker', 'local_speaker'] = 'camera_speaker'
    confirmed_test_device: Literal[True]
    reminders: bool = False
    reminder_interval: int = Field(default=60, ge=5, le=300)


class TriggerRequest(BaseModel):
    event: Literal['trap_alarm', 'trap_reminder', 'comfort', 'door_block', 'door_obstruction', 'smoking', 'door_opened', 'stop']
    prepare: bool = False


class ConfirmationRequest(BaseModel):
    heard: bool
    first_audio_ms: float | None = Field(default=None, ge=0, le=120000)
    playback_complete: bool | None = None
    quality: Literal['clear', 'stuttering', 'quiet', 'distorted', 'unknown'] = 'unknown'
    note: str = Field(default='', max_length=1000)


def get_lab(request):
    runtime = get_runtime_optional(request)
    if not runtime or not runtime.voice_service or not runtime.elevator_service:
        raise HTTPException(503, '语音或设备服务尚未就绪')
    with _creation_lock:
        if not getattr(runtime, 'voice_lab', None):
            runtime.voice_lab = VoiceLabService(runtime)
    return runtime, runtime.voice_lab


def call(action, *args, **kwargs):
    try:
        return action(*args, **kwargs)
    except KeyError:
        raise HTTPException(404, '测试会话或任务不存在，可能已重启或过期')
    except (ValueError, RuntimeError) as exc:
        messages = {'voice_disabled':'请先在系统配置中启用语音并保存',
                    'test_session_stopped':'会话已结束，请重新创建测试会话',
                    'voice_queue_full':'语音队列已满，请停止旧测试后再试',
                    'too_many_test_sessions':'活动测试会话过多，请先结束旧会话',
                    'test_job_not_finished':'任务尚未完成，不能确认听感'}
        raise HTTPException(409, messages.get(str(exc), '语音任务无法提交，请检查设置或重新创建会话'))


@router.post('/sessions', status_code=201)
def create_session(body: SessionRequest, request: Request):
    runtime, lab = get_lab(request)
    elevator = runtime.elevator_service.get_elevator(body.elevator_id)
    if elevator is None:
        raise HTTPException(404, '测试设备不存在')
    return call(lab.create, elevator, body.target, body.reminders, body.reminder_interval)


@router.get('/sessions/{identifier}')
def session_status(identifier: str, request: Request):
    _, lab = get_lab(request)
    return call(lab.get, identifier)


@router.post('/sessions/{identifier}/events', status_code=202)
def trigger(identifier: str, body: TriggerRequest, request: Request):
    _, lab = get_lab(request)
    return call(lab.trigger, identifier, body.event, prepare=body.prepare)


@router.delete('/sessions/{identifier}')
def stop(identifier: str, request: Request):
    _, lab = get_lab(request)
    return call(lab.stop, identifier)


@router.post('/sessions/{identifier}/jobs/{job_id}/audible')
def audible(identifier: str, job_id: str, body: ConfirmationRequest, request: Request):
    _, lab = get_lab(request)
    return call(lab.confirm, identifier, job_id, body.heard, body.first_audio_ms,
                body.playback_complete, body.quality, body.note)
