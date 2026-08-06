import uuid
from datetime import date as date_type

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.application.aging_service import customer_aging
from app.application.customer_service import (
    create_customer_payment_plan,
    create_customer_promise,
    customer_communication_history,
    customer_contact_stats,
    customer_detail,
    customer_payment_behavior,
    list_customers,
)
from app.core.deps import get_current_user, require_permission
from app.infrastructure.db.models import AppUser
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/customers", tags=["customers"], dependencies=[Depends(require_permission("customers:view"))])


def _has_financial_access(user: AppUser) -> bool:
    return "customers:view_financial" in {p.code for role in user.roles for p in role.permissions}


@router.get("")
def get_customers(
    search: str | None = None,
    branch: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    result = list_customers(db, search, branch, page, page_size)
    if not _has_financial_access(user):
        for item in result["items"]:
            item.pop("balance", None)
    return result


@router.get("/{customer_id}")
def get_customer(customer_id: uuid.UUID, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    detail = customer_detail(db, customer_id)
    if not detail:
        raise HTTPException(status_code=404, detail="العميل غير موجود")
    if not _has_financial_access(user):
        for field in ("balance", "credit_limit", "invoices", "payments"):
            detail.pop(field, None)
    return detail


@router.get("/{customer_id}/aging")
def get_customer_aging(
    customer_id: uuid.UUID, db: Session = Depends(get_db), user: AppUser = Depends(require_permission("customers:view_financial"))
):
    return customer_aging(db, customer_id)


@router.get("/{customer_id}/communication-history")
def get_communication_history(customer_id: uuid.UUID, db: Session = Depends(get_db)):
    return customer_communication_history(db, customer_id)


@router.get("/{customer_id}/contact-stats")
def get_contact_stats(customer_id: uuid.UUID, db: Session = Depends(get_db)):
    return customer_contact_stats(db, customer_id)


@router.get("/{customer_id}/payment-behavior")
def get_payment_behavior(customer_id: uuid.UUID, db: Session = Depends(get_db)):
    return customer_payment_behavior(db, customer_id)


class PromiseIn(BaseModel):
    case_id: uuid.UUID
    promised_amount: float
    promised_date: date_type


@router.post("/{customer_id}/promises")
def create_promise(
    customer_id: uuid.UUID, body: PromiseIn, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)
):
    promise = create_customer_promise(db, customer_id, body.case_id, body.promised_amount, body.promised_date, user.id)
    return {
        "id": str(promise.id),
        "case_id": str(promise.case_id),
        "promised_amount": float(promise.promised_amount),
        "promised_date": promise.promised_date.isoformat(),
        "status": promise.status,
    }


class PaymentPlanIn(BaseModel):
    case_id: uuid.UUID
    total_amount: float
    installment_count: int
    start_date: date_type


@router.post("/{customer_id}/payment-plans")
def create_payment_plan(
    customer_id: uuid.UUID, body: PaymentPlanIn, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)
):
    if body.installment_count < 1:
        raise HTTPException(status_code=400, detail="عدد الأقساط يجب أن يكون ١ على الأقل")
    plan = create_customer_payment_plan(db, body.case_id, body.total_amount, body.installment_count, body.start_date)
    return {
        "id": str(plan.id),
        "case_id": str(plan.case_id),
        "total_amount": float(plan.total_amount),
        "installment_count": plan.installment_count,
        "start_date": plan.start_date.isoformat(),
        "status": plan.status,
        "installments": [
            {"id": str(i.id), "due_date": i.due_date.isoformat(), "amount": float(i.amount), "status": i.status}
            for i in plan.installments
        ],
    }
