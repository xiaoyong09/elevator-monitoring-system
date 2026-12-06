from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..runtime_context import get_runtime_optional, set_runtime_component
from ..services.auth_service import require_write_access


router = APIRouter(prefix="/api/assignees", tags=["责任人管理"])

def set_assignee_db(db_service):
    set_runtime_component("db_service", db_service)


def get_assignee_db(request: Request = None):
    runtime = get_runtime_optional(request)
    if runtime and runtime.db_service is not None:
        return runtime.db_service
    return None


def _require_assignee_db(db):
    if not db:
        raise HTTPException(status_code=500, detail="服务未初始化")
    return db


class AssigneeRequest(BaseModel):
    name: str = Field(..., description="责任人姓名")
    phone: str = ""
    wechat_openid: str = ""
    is_active: bool = True
    notes: str = ""


class AssigneeResponse(BaseModel):
    id: str
    name: str
    phone: str
    wechat_openid: str
    is_active: bool
    notes: str
    created_at: Optional[str]
    updated_at: Optional[str]


@router.get("", response_model=List[AssigneeResponse])
async def list_assignees(db=Depends(get_assignee_db)):
    db = _require_assignee_db(db)
    return [item.to_dict() for item in db.get_assignees()]


@router.post("", response_model=AssigneeResponse)
async def create_assignee(req: AssigneeRequest, db=Depends(get_assignee_db), _: None = Depends(require_write_access)):
    db = _require_assignee_db(db)
    assignee = db.create_assignee(
        name=req.name,
        phone=req.phone,
        wechat_openid=req.wechat_openid,
        is_active=req.is_active,
        notes=req.notes,
    )
    return assignee.to_dict()


@router.put("/{assignee_id}", response_model=AssigneeResponse)
async def update_assignee(
    assignee_id: str,
    req: AssigneeRequest,
    db=Depends(get_assignee_db),
    _: None = Depends(require_write_access),
):
    db = _require_assignee_db(db)
    assignee = db.get_assignee(assignee_id)
    if not assignee:
        raise HTTPException(status_code=404, detail="责任人不存在")

    assignee.name = req.name
    assignee.phone = req.phone
    assignee.wechat_openid = req.wechat_openid
    assignee.is_active = req.is_active
    assignee.notes = req.notes
    db.save_assignee(assignee)
    return assignee.to_dict()
