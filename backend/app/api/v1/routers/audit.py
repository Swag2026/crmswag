from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.application.audit_service import list_events
from app.core.deps import require_permission
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/audit", tags=["audit"], dependencies=[Depends(require_permission("audit:view"))])


@router.get("")
def get_audit_log(
    action: str | None = None,
    user_email: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return list_events(db, action, user_email, page, page_size)
