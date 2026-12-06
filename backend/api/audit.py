"""
Audit log API routes.
"""

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from .config import get_config
from ..services.audit_service import read_audit_events


router = APIRouter(prefix="/api/audit", tags=["audit"])


class AuditLogListResponse(BaseModel):
    items: list[dict]
    total: int
    applied_filters: dict


@router.get("/logs", response_model=AuditLogListResponse)
async def list_audit_logs(
    request: Request,
    limit: int = Query(100, ge=1, le=500),
    action: str = "",
    resource_type: str = "",
    resource_id: str = "",
    query: str = "",
    start_date: str = "",
    end_date: str = "",
):
    config = get_config(request)
    if not config:
        raise HTTPException(status_code=500, detail="配置未初始化")

    items = read_audit_events(
        config,
        limit=limit,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        query=query,
        start_date=start_date,
        end_date=end_date,
    )
    return {
        "items": items,
        "total": len(items),
        "applied_filters": {
            "limit": limit,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "query": query,
            "start_date": start_date,
            "end_date": end_date,
        },
    }
