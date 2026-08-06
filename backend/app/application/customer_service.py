from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.infrastructure.db.models import Customer, Invoice, Payment


def list_customers(db: Session, search: str | None, branch: str | None, page: int, page_size: int) -> dict:
    balance_subq = (
        db.query(Invoice.customer_id, func.sum(Invoice.amount_residual).label("balance"))
        .filter(Invoice.amount_residual > 0)
        .group_by(Invoice.customer_id)
        .subquery()
    )

    query = db.query(Customer, balance_subq.c.balance).outerjoin(balance_subq, balance_subq.c.customer_id == Customer.id)

    if search:
        like = f"%{search}%"
        query = query.filter(or_(Customer.name.ilike(like), Customer.city.ilike(like)))
    if branch:
        query = query.filter(Customer.branch == branch)

    total = query.count()
    rows = query.order_by(balance_subq.c.balance.desc().nullslast()).offset((page - 1) * page_size).limit(page_size).all()

    items = [
        {
            "id": str(c.id),
            "name": c.name,
            "city": c.city,
            "branch": c.branch,
            "segment": c.segment,
            "account_owner_name": c.account_owner_name,
            "balance": float(balance or 0),
        }
        for c, balance in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def customer_detail(db: Session, customer_id) -> dict | None:
    customer = db.query(Customer).filter_by(id=customer_id).one_or_none()
    if not customer:
        return None

    balance = (
        db.query(func.coalesce(func.sum(Invoice.amount_residual), 0))
        .filter(Invoice.customer_id == customer_id, Invoice.amount_residual > 0)
        .scalar()
    )
    invoices = (
        db.query(Invoice).filter_by(customer_id=customer_id).order_by(Invoice.invoice_date.desc()).limit(100).all()
    )
    payments = (
        db.query(Payment).filter_by(customer_id=customer_id).order_by(Payment.payment_date.desc()).limit(100).all()
    )

    return {
        "id": str(customer.id),
        "name": customer.name,
        "city": customer.city,
        "branch": customer.branch,
        "segment": customer.segment,
        "account_owner_name": customer.account_owner_name,
        "credit_limit": float(customer.credit_limit),
        "balance": float(balance or 0),
        "invoices": [
            {
                "id": str(i.id),
                "invoice_number": i.invoice_number,
                "invoice_date": i.invoice_date.isoformat() if i.invoice_date else None,
                "due_date": i.due_date.isoformat() if i.due_date else None,
                "amount_total": float(i.amount_total),
                "amount_residual": float(i.amount_residual),
                "payment_state": i.payment_state,
                "currency": i.currency,
            }
            for i in invoices
        ],
        "payments": [
            {
                "id": str(p.id),
                "reference": p.reference,
                "payment_date": p.payment_date.isoformat() if p.payment_date else None,
                "amount": float(p.amount),
                "method": p.method,
                "state": p.state,
            }
            for p in payments
        ],
    }


# ---------------------------------------------------------------------------
# Enhanced customer profile (Prompt 8)
# ---------------------------------------------------------------------------

import uuid  # noqa: E402
from datetime import date, timedelta  # noqa: E402

from app.infrastructure.db.models import (  # noqa: E402
    AppUser,
    CollectionActivity,
    CollectionCase,
    Installment,
    PaymentPlan,
    PromiseToPay,
    RiskScore,
)


def customer_communication_history(db: Session, customer_id: uuid.UUID) -> list[dict]:
    rows = (
        db.query(CollectionActivity, AppUser.full_name)
        .join(CollectionCase, CollectionCase.id == CollectionActivity.case_id)
        .outerjoin(AppUser, AppUser.id == CollectionActivity.created_by_id)
        .filter(CollectionCase.customer_id == customer_id)
        .order_by(CollectionActivity.created_at.desc())
        .all()
    )
    return [
        {
            "date": (a.completed_at or a.created_at).isoformat() if (a.completed_at or a.created_at) else None,
            "type": a.type,
            "outcome": a.outcome,
            "notes": a.notes,
            "agent_name": agent_name,
            "case_id": str(a.case_id),
        }
        for a, agent_name in rows
    ]


def customer_contact_stats(db: Session, customer_id: uuid.UUID) -> dict:
    activities = (
        db.query(CollectionActivity)
        .join(CollectionCase, CollectionCase.id == CollectionActivity.case_id)
        .filter(CollectionCase.customer_id == customer_id)
        .order_by(CollectionActivity.created_at)
        .all()
    )
    total_calls = sum(1 for a in activities if a.type == "call")
    total_visits = sum(1 for a in activities if a.type == "visit")
    total_emails = sum(1 for a in activities if a.type == "email")
    last_contact_date = None
    if activities:
        last_contact_date = max((a.completed_at or a.created_at) for a in activities if (a.completed_at or a.created_at))

    dates = sorted((a.completed_at or a.created_at) for a in activities if (a.completed_at or a.created_at))
    gaps = [(dates[i + 1] - dates[i]).days for i in range(len(dates) - 1)] if len(dates) > 1 else []
    avg_response_days = round(sum(gaps) / len(gaps), 1) if gaps else 0.0

    return {
        "total_calls": total_calls,
        "total_visits": total_visits,
        "total_emails": total_emails,
        "last_contact_date": last_contact_date.isoformat() if last_contact_date else None,
        "avg_response_days": avg_response_days,
    }


def customer_payment_behavior(db: Session, customer_id: uuid.UUID) -> dict:
    today = date.today()
    paid_invoices = (
        db.query(Invoice).filter(Invoice.customer_id == customer_id, Invoice.amount_residual <= 0, Invoice.due_date.isnot(None)).all()
    )
    last_payment = db.query(func.max(Payment.payment_date)).filter(Payment.customer_id == customer_id).scalar()

    delays = []
    if paid_invoices and last_payment:
        delays = [max((last_payment - inv.due_date).days, 0) for inv in paid_invoices]
    avg_delay_days = round(sum(delays) / len(delays), 1) if delays else 0.0

    risk = db.query(RiskScore).filter_by(customer_id=customer_id).one_or_none()
    payment_score = float(risk.payment_score) if risk else 50.0
    default_probability = float(risk.default_probability) if risk else 0.0

    d90 = today - timedelta(days=90)
    d180 = today - timedelta(days=180)
    recent = db.query(func.coalesce(func.sum(Payment.amount), 0)).filter(Payment.customer_id == customer_id, Payment.payment_date >= d90).scalar()
    prior = (
        db.query(func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.customer_id == customer_id, Payment.payment_date >= d180, Payment.payment_date < d90)
        .scalar()
    )
    recent, prior = float(recent), float(prior)
    if recent > prior * 1.05:
        trend = "improving"
    elif recent < prior * 0.95:
        trend = "worsening"
    else:
        trend = "stable"

    return {
        "avg_delay_days": avg_delay_days,
        "payment_score": payment_score,
        "default_probability": default_probability,
        "trend": trend,
    }


def create_customer_promise(db: Session, customer_id: uuid.UUID, case_id: uuid.UUID, promised_amount: float, promised_date, user_id: uuid.UUID) -> PromiseToPay:
    promise = PromiseToPay(case_id=case_id, promised_amount=promised_amount, promised_date=promised_date, created_by_id=user_id)
    db.add(promise)
    db.commit()
    db.refresh(promise)
    return promise


def create_customer_payment_plan(db: Session, case_id: uuid.UUID, total_amount: float, installment_count: int, start_date) -> PaymentPlan:
    from dateutil.relativedelta import relativedelta

    plan = PaymentPlan(case_id=case_id, total_amount=total_amount, installment_count=installment_count, start_date=start_date)
    db.add(plan)
    db.flush()

    installment_amount = round(total_amount / installment_count, 2)
    for i in range(installment_count):
        due_date = start_date + relativedelta(months=i)
        db.add(Installment(plan_id=plan.id, due_date=due_date, amount=installment_amount))
    db.commit()
    db.refresh(plan)
    return plan
