import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.application.notification_service import list_notifications, mark_all_read, mark_read, unread_count
from app.core.deps import get_current_user
from app.infrastructure.db.models import AppUser
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("")
def get_notifications(
    unread_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    return list_notifications(db, user.id, unread_only, page, page_size)


@router.get("/unread-count")
def get_unread_count(db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    return {"count": unread_count(db, user.id)}


@router.post("/{notification_id}/read")
def read_notification(notification_id: uuid.UUID, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    mark_read(db, user.id, notification_id)
    return {"ok": True}


@router.post("/mark-all-read")
def read_all(db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    mark_all_read(db, user.id)
    return {"ok": True}
