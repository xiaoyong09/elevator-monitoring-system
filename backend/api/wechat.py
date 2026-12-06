from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .assignees import get_assignee_db
from .config import get_config, persist_runtime_config
from .work_orders import get_work_order_service
from ..services.auth_service import require_write_access
from ..services.wechat_push_service import WeChatPushService


router = APIRouter(prefix="/api/wechat", tags=["公众号推送"])


class WeChatStatusResponse(BaseModel):
    configured: bool
    validation_status: str
    validation_error: str
    validated_at: str
    missing_fields: List[str]
    assignee_count: int
    openid_ready_count: int
    openid_missing_count: int
    openid_missing_assignees: List[Dict[str, str]]


class WeChatTestMessageRequest(BaseModel):
    assignee_id: str


def get_missing_fields(config) -> List[str]:
    return WeChatPushService(config).get_missing_config_fields()


@router.get("/status", response_model=WeChatStatusResponse)
async def get_wechat_status(request: Request):
    config = get_config(request)
    db = get_assignee_db(request)
    if not config:
        raise HTTPException(status_code=500, detail="配置未初始化")

    missing_fields = get_missing_fields(config)
    assignees = db.get_assignees(active_only=True) if db else []
    openid_ready_count = sum(1 for item in assignees if str(item.wechat_openid or "").strip())
    openid_missing_assignees = [
        {
            "id": item.id,
            "name": item.name,
            "phone": item.phone,
        }
        for item in assignees
        if not str(item.wechat_openid or "").strip()
    ]

    return {
        "configured": len(missing_fields) == 0,
        "validation_status": getattr(config, "wechat_validation_status", "never") or "never",
        "validation_error": getattr(config, "wechat_validation_error", "") or "",
        "validated_at": getattr(config, "wechat_validated_at", "") or "",
        "missing_fields": missing_fields,
        "assignee_count": len(assignees),
        "openid_ready_count": openid_ready_count,
        "openid_missing_count": len(openid_missing_assignees),
        "openid_missing_assignees": openid_missing_assignees,
    }


@router.post("/test-message")
async def send_wechat_test_message(
    req: WeChatTestMessageRequest,
    request: Request,
    _: None = Depends(require_write_access),
):
    config = get_config(request)
    db = get_assignee_db(request)
    work_order_service = get_work_order_service(request)
    if not config or not db or not work_order_service:
        raise HTTPException(status_code=500, detail="服务未初始化")

    missing_fields = get_missing_fields(config)
    if missing_fields:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "wechat_not_configured",
                "missing_fields": missing_fields,
            },
        )

    assignee = db.get_assignee(req.assignee_id)
    if not assignee or not assignee.wechat_openid:
        config.wechat_validation_status = "failed"
        config.wechat_validation_error = "missing_openid"
        config.wechat_validated_at = ""
        persist_runtime_config(config, request=request)
        raise HTTPException(
            status_code=400,
            detail={
                "code": "openid_not_ready",
            },
        )

    result = work_order_service.wechat_push_service.send_test_message(assignee)
    config.wechat_validation_status = "success" if result["success"] else "failed"
    config.wechat_validation_error = result["message_error"]
    if result["success"]:
        from datetime import datetime

        config.wechat_validated_at = datetime.now().isoformat()
    else:
        config.wechat_validated_at = ""

    persist_runtime_config(config, request=request)

    if not result["success"]:
        raise HTTPException(
            status_code=400,
            detail={
                "code": result["message_error"] or "wechat_test_failed",
            },
        )

    return {"message": "测试消息发送成功", "message_id": result["message_id"]}
