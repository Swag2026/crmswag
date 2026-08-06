import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.application.risk_service import get_credit_score, get_customer_risk, priority_list, risk_summary
from app.core.deps import require_permission
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/risk", tags=["risk"], dependencies=[Depends(require_permission("customers:view_financial"))])


@router.get("/summary")
def get_risk_summary(db: Session = Depends(get_db)):
    return risk_summary(db)


@router.get("/priority")
def get_priority_list(
    band: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return priority_list(db, band, page, page_size)


@router.get("/{customer_id}")
def get_risk(customer_id: uuid.UUID, db: Session = Depends(get_db)):
    result = get_customer_risk(db, customer_id)
    return result or {"risk_score": None, "message": "لم يُحسب تقييم مخاطر لهذا العميل بعد"}


@router.get("/{customer_id}/credit-score")
def get_customer_credit_score(customer_id: uuid.UUID, db: Session = Depends(get_db)):
    return get_credit_score(db, customer_id)
