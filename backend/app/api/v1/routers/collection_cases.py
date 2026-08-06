import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.application import collection_service
from app.core.deps import get_current_user, require_permission
from app.domain.collection import InvalidTransition
from app.infrastructure.db.models import AppUser, Collector, CollectionCase
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/collection-cases", tags=["collection-cases"])


def _own_collector_id(db: Session, user: AppUser) -> uuid.UUID | None:
    """Collectors are scoped to their own cases; other roles see everything."""
    role_codes = {r.code for r in user.roles}
    if role_codes - {"collector"}:
        return None
    collector = db.query(Collector).filter_by(app_user_id=user.id).one_or_none()
    return collector.id if collector else uuid.UUID(int=0)  # no collector row -> matches nothing


def _assert_case_access(db: Session, user: AppUser, case_id: uuid.UUID) -> None:
    """The list endpoint scopes collectors to their own cases; every
    single-case endpoint (detail, transition, activity, promise) must
    enforce the same rule, or a collector can act on any case by ID."""
    only_collector_id = _own_collector_id(db, user)
    if only_collector_id is None:
        return
    case = db.query(CollectionCase).filter_by(id=case_id).one_or_none()
    if not case or case.collector_id != only_collector_id:
        raise HTTPException(status_code=404, detail="الحالة غير موجودة")


@router.get("", dependencies=[Depends(require_permission("customers:view"))])
def get_cases(
    status: str | None = None,
    collector_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    only_collector_id = _own_collector_id(db, user)
    return collection_service.list_cases(db, status, collector_id, only_collector_id, page, page_size, customer_id=customer_id)


@router.get("/{case_id}", dependencies=[Depends(require_permission("customers:view"))])
def get_case(case_id: uuid.UUID, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    _assert_case_access(db, user, case_id)
    detail = collection_service.case_detail(db, case_id)
    if not detail:
        raise HTTPException(status_code=404, detail="الحالة غير موجودة")
    return detail


class AssignRequest(BaseModel):
    collector_id: uuid.UUID


@router.post("/{case_id}/assign", dependencies=[Depends(require_permission("customers:view_financial"))])
def assign(case_id: uuid.UUID, body: AssignRequest, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    collection_service.assign_collector(db, case_id, body.collector_id, user)
    return {"ok": True}


class TransitionRequest(BaseModel):
    status: str
    reason: str | None = None


@router.post("/{case_id}/transition", dependencies=[Depends(require_permission("customers:view"))])
def transition(case_id: uuid.UUID, body: TransitionRequest, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    _assert_case_access(db, user, case_id)
    try:
        collection_service.transition_status(db, case_id, body.status, body.reason, user)
    except InvalidTransition as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True}


class ActivityRequest(BaseModel):
    type: str
    notes: str | None = None
    outcome: str | None = None


@router.post("/{case_id}/activities", dependencies=[Depends(require_permission("customers:view"))])
def add_activity(case_id: uuid.UUID, body: ActivityRequest, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    _assert_case_access(db, user, case_id)
    collection_service.log_activity(db, case_id, body.type, body.notes, body.outcome, user)
    return {"ok": True}


class PromiseRequest(BaseModel):
    amount: float
    promised_date: str  # YYYY-MM-DD


@router.post("/{case_id}/promises", dependencies=[Depends(require_permission("customers:view"))])
def add_promise(case_id: uuid.UUID, body: PromiseRequest, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    from datetime import date

    _assert_case_access(db, user, case_id)
    promised_date = date.fromisoformat(body.promised_date)
    collection_service.record_promise(db, case_id, body.amount, promised_date, user)
    return {"ok": True}
