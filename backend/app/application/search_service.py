"""Unified advanced search across customers, scoped by everything the
original spec asked for except "national ID" (رقم الهوية) — no such field
exists anywhere in the synced Odoo data (checked during Phase 1 field
discovery), so it's honestly left out rather than faked.
"""

import uuid

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.application.region_service import SAUDI_CITY_TO_REGION, get_region_from_city
from app.infrastructure.db.models import Collector, CollectionCase, Customer, Invoice, Payment, SavedSearch


def search_customers(
    db: Session,
    q: str | None,
    city: str | None,
    branch: str | None,
    collector_id: uuid.UUID | None,
    status: str | None,
    balance_min: float | None,
    balance_max: float | None,
    page: int,
    page_size: int,
    region: str | None = None,
    segment: str | None = None,
    national_id: str | None = None,
    last_payment_from: str | None = None,
    last_payment_to: str | None = None,
    due_date_from: str | None = None,
    due_date_to: str | None = None,
) -> dict:
    note = None
    if national_id:
        note = "ملاحظة: رقم الهوية غير متوفر في مصدر البيانات"
    balance_subq = (
        db.query(Invoice.customer_id, func.sum(Invoice.amount_residual).label("balance"))
        .filter(Invoice.amount_residual > 0)
        .group_by(Invoice.customer_id)
        .subquery()
    )

    # Most recent (highest opened_at) non-closed case per customer, for status/collector filters.
    case_subq = (
        db.query(
            CollectionCase.customer_id,
            CollectionCase.status.label("case_status"),
            CollectionCase.collector_id.label("case_collector_id"),
            func.row_number()
            .over(partition_by=CollectionCase.customer_id, order_by=CollectionCase.opened_at.desc())
            .label("rn"),
        )
        .subquery()
    )
    case_latest = db.query(case_subq).filter(case_subq.c.rn == 1).subquery()

    query = (
        db.query(Customer, balance_subq.c.balance, case_latest.c.case_status, case_latest.c.case_collector_id)
        .outerjoin(balance_subq, balance_subq.c.customer_id == Customer.id)
        .outerjoin(case_latest, case_latest.c.customer_id == Customer.id)
    )

    if q:
        like = f"%{q}%"
        invoice_match = db.query(Invoice.customer_id).filter(Invoice.invoice_number.ilike(like)).subquery()
        query = query.filter(
            or_(
                Customer.name.ilike(like),
                Customer.city.ilike(like),
                Customer.phone.ilike(like),
                Customer.mobile.ilike(like),
                Customer.id.in_(invoice_match),
            )
        )
    if city:
        query = query.filter(Customer.city == city)
    if branch:
        query = query.filter(Customer.branch == branch)
    if collector_id:
        query = query.filter(case_latest.c.case_collector_id == collector_id)
    if status:
        query = query.filter(case_latest.c.case_status == status)
    if balance_min is not None:
        query = query.filter(func.coalesce(balance_subq.c.balance, 0) >= balance_min)
    if balance_max is not None:
        query = query.filter(func.coalesce(balance_subq.c.balance, 0) <= balance_max)
    if segment:
        query = query.filter(Customer.segment == segment)
    if region:
        cities_in_region = [c for c, r in SAUDI_CITY_TO_REGION.items() if r == region]
        if cities_in_region:
            query = query.filter(or_(Customer.city.in_(cities_in_region), Customer.region == region))
        else:
            query = query.filter(or_(Customer.city == region, Customer.region == region))
    if last_payment_from or last_payment_to:
        last_payment_subq = (
            db.query(Payment.customer_id, func.max(Payment.payment_date).label("last_payment"))
            .group_by(Payment.customer_id)
            .subquery()
        )
        query = query.join(last_payment_subq, last_payment_subq.c.customer_id == Customer.id)
        if last_payment_from:
            query = query.filter(last_payment_subq.c.last_payment >= last_payment_from)
        if last_payment_to:
            query = query.filter(last_payment_subq.c.last_payment <= last_payment_to)
    if due_date_from or due_date_to:
        due_date_match = db.query(Invoice.customer_id)
        if due_date_from:
            due_date_match = due_date_match.filter(Invoice.due_date >= due_date_from)
        if due_date_to:
            due_date_match = due_date_match.filter(Invoice.due_date <= due_date_to)
        query = query.filter(Customer.id.in_(due_date_match.subquery()))

    total = query.count()
    rows = query.order_by(balance_subq.c.balance.desc().nullslast()).offset((page - 1) * page_size).limit(page_size).all()

    items = [
        {
            "id": str(c.id),
            "name": c.name,
            "city": c.city,
            "phone": c.phone,
            "mobile": c.mobile,
            "branch": c.branch,
            "balance": float(balance or 0),
            "case_status": case_status,
        }
        for c, balance, case_status, _ in rows
    ]
    result = {"items": items, "total": total, "page": page, "page_size": page_size}
    if note:
        result["note"] = note
    return result


# ---------------------------------------------------------------------------
# Saved searches (Prompt 9)
# ---------------------------------------------------------------------------


def create_saved_search(db: Session, user_id: uuid.UUID, name: str, filters: dict) -> SavedSearch:
    saved = SavedSearch(user_id=user_id, name=name, filters=filters)
    db.add(saved)
    db.commit()
    db.refresh(saved)
    return saved


def list_saved_searches(db: Session, user_id: uuid.UUID) -> list[dict]:
    rows = db.query(SavedSearch).filter_by(user_id=user_id).order_by(SavedSearch.created_at.desc()).all()
    return [{"id": str(r.id), "name": r.name, "filters": r.filters, "created_at": r.created_at.isoformat()} for r in rows]


def delete_saved_search(db: Session, user_id: uuid.UUID, saved_search_id: uuid.UUID) -> bool:
    row = db.query(SavedSearch).filter_by(id=saved_search_id, user_id=user_id).one_or_none()
    if not row:
        return False
    db.delete(row)
    db.commit()
    return True
