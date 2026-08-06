import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.application.audit_service import log_event
from app.application.collection_service import (
    collector_leaderboard,
    collector_performance,
    list_collectors,
    update_collector_target,
)
from app.core.deps import get_current_user, require_permission
from app.infrastructure.db.models import AppUser
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/collectors", tags=["collectors"], dependencies=[Depends(require_permission("customers:view"))])


@router.get("")
def get_collectors(db: Session = Depends(get_db)):
    return list_collectors(db)


@router.get("/leaderboard")
def get_leaderboard(db: Session = Depends(get_db)):
    return collector_leaderboard(db)


@router.get("/{collector_id}/performance")
def get_collector_performance(collector_id: uuid.UUID, db: Session = Depends(get_db)):
    result = collector_performance(db, collector_id)
    if not result:
        raise HTTPException(status_code=404, detail="المحصل غير موجود")
    return result


class TargetUpdateRequest(BaseModel):
    monthly_target: float


@router.patch("/{collector_id}/target")
def set_target(
    collector_id: uuid.UUID,
    body: TargetUpdateRequest,
    db: Session = Depends(get_db),
    user: AppUser = Depends(require_permission("customers:view_financial")),
):
    update_collector_target(db, collector_id, body.monthly_target)
    log_event(
        db,
        "collector_target_updated",
        user_id=user.id,
        user_email=user.email,
        entity_type="collector",
        entity_id=str(collector_id),
        details={"new_monthly_target": body.monthly_target},
    )
    return {"ok": True}
