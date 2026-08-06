"""Explainable, rule-based risk scoring — deliberately NOT a trained ML
model. There is no historical default/write-off data in this system yet
to train or calibrate one against (see README's open-decisions section
from Phase 0). Every input below is a real, auditable number pulled from
synced Odoo data or the collection workflow; `factors` is stored alongside
each score so a manager can see exactly why a customer landed where they did.

default_probability is intentionally set equal to risk_score (not a
separately-modeled number): without real default outcomes to calibrate
against, inventing a distinct-looking probability formula would just be
risk_score wearing a costume. When enough case outcomes (paid vs.
written-off) accumulate, this is the function to replace with a real
model — the API/DB shape won't need to change.
"""

import uuid
from datetime import date, timedelta

from sqlalchemy import Float, func
from sqlalchemy.orm import Session

from app.application.aging_service import bucket_case
from app.infrastructure.db.models import Customer, Invoice, Payment, PromiseToPay, CollectionCase, RiskScore

# Weight applied to each aging bucket's share of the balance — older money owed
# contributes more to aging_severity. 0 = not yet due, 1 = fully in the worst bucket.
BUCKET_WEIGHT = {
    "current": 0.0,
    "0-30": 0.15,
    "31-60": 0.30,
    "61-90": 0.50,
    "91-120": 0.70,
    "121-180": 0.85,
    "180+": 1.0,
}


def _customer_factors(db: Session, customer_id: uuid.UUID) -> dict | None:
    total_balance = (
        db.query(func.coalesce(func.sum(Invoice.amount_residual), 0))
        .filter(Invoice.customer_id == customer_id, Invoice.amount_residual > 0)
        .scalar()
    )
    total_balance = float(total_balance)
    if total_balance <= 0:
        return None

    total_overdue = (
        db.query(func.coalesce(func.sum(Invoice.amount_residual), 0))
        .filter(Invoice.customer_id == customer_id, Invoice.amount_residual > 0, Invoice.due_date < date.today())
        .scalar()
    )
    overdue_ratio = float(total_overdue) / total_balance

    bucket_col = bucket_case()
    bucket_rows = (
        db.query(bucket_col, func.sum(Invoice.amount_residual).label("amount"))
        .filter(Invoice.customer_id == customer_id, Invoice.amount_residual > 0)
        .group_by(bucket_col)
        .all()
    )
    aging_severity = sum(BUCKET_WEIGHT.get(bucket, 0) * float(amount or 0) for bucket, amount in bucket_rows) / total_balance

    promise_counts = (
        db.query(PromiseToPay.status, func.count(PromiseToPay.id))
        .join(CollectionCase, CollectionCase.id == PromiseToPay.case_id)
        .filter(CollectionCase.customer_id == customer_id)
        .group_by(PromiseToPay.status)
        .all()
    )
    promise_map = dict(promise_counts)
    total_promises = sum(promise_map.values())
    broken_promise_ratio = (promise_map.get("broken", 0) / total_promises) if total_promises else 0.0

    last_payment_date = (
        db.query(func.max(Payment.payment_date)).filter(Payment.customer_id == customer_id, Payment.state == "paid").scalar()
    )
    days_since_last_payment = (date.today() - last_payment_date).days if last_payment_date else 365
    days_since_last_payment_norm = min(days_since_last_payment / 180.0, 1.0)

    has_active_escalation = (
        db.query(CollectionCase)
        .filter(CollectionCase.customer_id == customer_id, CollectionCase.status.in_(["escalated", "legal"]))
        .first()
        is not None
    )

    return {
        "total_balance": round(total_balance, 2),
        "total_overdue": round(float(total_overdue), 2),
        "overdue_ratio": round(overdue_ratio, 4),
        "aging_severity": round(aging_severity, 4),
        "broken_promise_ratio": round(broken_promise_ratio, 4),
        "total_promises": total_promises,
        "days_since_last_payment": days_since_last_payment,
        "has_active_escalation": has_active_escalation,
    }


def _score_from_factors(factors: dict) -> dict:
    days_norm = min(factors["days_since_last_payment"] / 180.0, 1.0)
    escalation_bump = 1.0 if factors["has_active_escalation"] else 0.0

    risk_score = 100 * (
        0.35 * factors["overdue_ratio"]
        + 0.30 * factors["aging_severity"]
        + 0.15 * factors["broken_promise_ratio"]
        + 0.15 * days_norm
        + 0.05 * escalation_bump
    )
    risk_score = round(min(max(risk_score, 0), 100), 1)

    payment_score = 100 * (1 - 0.5 * factors["broken_promise_ratio"] - 0.3 * days_norm - 0.2 * factors["overdue_ratio"])
    payment_score = round(min(max(payment_score, 0), 100), 1)

    if risk_score >= 75:
        band = "critical"
    elif risk_score >= 50:
        band = "high"
    elif risk_score >= 25:
        band = "medium"
    else:
        band = "low"

    return {
        "risk_score": risk_score,
        "payment_score": payment_score,
        "default_probability": risk_score,  # see module docstring
        "risk_band": band,
    }


def compute_customer_risk(db: Session, customer_id: uuid.UUID) -> dict | None:
    factors = _customer_factors(db, customer_id)
    if factors is None:
        return None
    return {**_score_from_factors(factors), "factors": factors}


def recompute_all(db: Session) -> int:
    customer_ids = [
        row.id
        for row in db.query(Customer.id)
        .join(Invoice, Invoice.customer_id == Customer.id)
        .filter(Invoice.amount_residual > 0)
        .distinct()
        .all()
    ]

    updated = 0
    for customer_id in customer_ids:
        result = compute_customer_risk(db, customer_id)
        if not result:
            continue
        existing = db.query(RiskScore).filter_by(customer_id=customer_id).one_or_none()
        if existing:
            existing.risk_score = result["risk_score"]
            existing.payment_score = result["payment_score"]
            existing.default_probability = result["default_probability"]
            existing.risk_band = result["risk_band"]
            existing.factors = result["factors"]
            db.add(existing)
        else:
            db.add(
                RiskScore(
                    customer_id=customer_id,
                    risk_score=result["risk_score"],
                    payment_score=result["payment_score"],
                    default_probability=result["default_probability"],
                    risk_band=result["risk_band"],
                    factors=result["factors"],
                )
            )
        updated += 1
        if updated % 500 == 0:
            db.commit()
    db.commit()
    return updated


def get_customer_risk(db: Session, customer_id: uuid.UUID) -> dict | None:
    row = db.query(RiskScore).filter_by(customer_id=customer_id).one_or_none()
    if not row:
        return None
    return {
        "risk_score": float(row.risk_score),
        "payment_score": float(row.payment_score),
        "default_probability": float(row.default_probability),
        "risk_band": row.risk_band,
        "factors": row.factors,
        "computed_at": row.computed_at.isoformat(),
    }


def priority_list(db: Session, band: str | None, page: int, page_size: int) -> dict:
    # Ranked by risk first, but tied purely on risk_score a SAR-0.31 leftover
    # residual and a SAR-500,000 balance can land on the same score (both
    # "100% overdue, oldest bucket") — balance as a tiebreaker keeps this a
    # genuinely useful call list instead of surfacing rounding dust first.
    balance = RiskScore.factors["total_balance"].astext.cast(Float)
    query = db.query(RiskScore, Customer).join(Customer, Customer.id == RiskScore.customer_id)
    if band:
        query = query.filter(RiskScore.risk_band == band)
    total = query.count()
    rows = query.order_by(RiskScore.risk_score.desc(), balance.desc()).offset((page - 1) * page_size).limit(page_size).all()
    items = [
        {
            "customer_id": str(c.id),
            "customer_name": c.name,
            "city": c.city,
            "branch": c.branch,
            "risk_score": float(r.risk_score),
            "payment_score": float(r.payment_score),
            "risk_band": r.risk_band,
            "total_balance": r.factors.get("total_balance"),
        }
        for r, c in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def risk_summary(db: Session) -> list[dict]:
    rows = db.query(RiskScore.risk_band, func.count(RiskScore.id)).group_by(RiskScore.risk_band).all()
    counts = {band: count for band, count in rows}
    order = ["critical", "high", "medium", "low"]
    labels = {"critical": "حرجة", "high": "مرتفعة", "medium": "متوسطة", "low": "منخفضة"}
    return [{"band": b, "label": labels[b], "count": counts.get(b, 0)} for b in order]


# ---------------------------------------------------------------------------
# Credit Score (Prompt 6) — creditworthiness (0-100, higher = better).
# Distinct from risk_score above, which measures collection difficulty.
# ---------------------------------------------------------------------------

CREDIT_LABELS = [
    (80, "ممتاز", "#22c55e"),
    (60, "جيد", "#3b82f6"),
    (40, "متوسط", "#eab308"),
    (20, "ضعيف", "#f97316"),
    (0, "خطر", "#ef4444"),
]


def get_credit_label(score: float) -> str:
    for threshold, label, _color in CREDIT_LABELS:
        if score >= threshold:
            return label
    return "خطر"


def _credit_label_color(score: float) -> tuple[str, str]:
    for threshold, label, color in CREDIT_LABELS:
        if score >= threshold:
            return label, color
    return "خطر", "#ef4444"


def compute_credit_score(db: Session, customer_id: uuid.UUID) -> dict:
    today = date.today()

    # Payment consistency (35%) — approximated from paid vs overdue invoice counts,
    # since we don't have a direct invoice<->payment reconciliation link.
    total_invoices = db.query(func.count(Invoice.id)).filter(Invoice.customer_id == customer_id).scalar() or 0
    paid_count = (
        db.query(func.count(Invoice.id))
        .filter(Invoice.customer_id == customer_id, Invoice.amount_residual <= 0)
        .scalar()
        or 0
    )
    payment_consistency = (paid_count / total_invoices * 100) if total_invoices else 50.0

    # Average payment delay (25%) — for fully-paid invoices, days between due_date and
    # the customer's most recent payment on/after that due date (best-effort proxy).
    overdue_paid = (
        db.query(Invoice)
        .filter(Invoice.customer_id == customer_id, Invoice.amount_residual <= 0, Invoice.due_date < today)
        .all()
    )
    if overdue_paid:
        last_payment_date = db.query(func.max(Payment.payment_date)).filter(Payment.customer_id == customer_id).scalar()
        if last_payment_date:
            delays = [max((last_payment_date - inv.due_date).days, 0) for inv in overdue_paid if inv.due_date]
            avg_days_late = sum(delays) / len(delays) if delays else 0
        else:
            avg_days_late = 30
    else:
        avg_days_late = 0
    avg_delay_score = max(0, 100 - (avg_days_late * 2))

    # Debt utilization (20%)
    customer = db.query(Customer).filter_by(id=customer_id).one()
    outstanding = (
        db.query(func.coalesce(func.sum(Invoice.amount_residual), 0))
        .filter(Invoice.customer_id == customer_id, Invoice.amount_residual > 0)
        .scalar()
    )
    outstanding = float(outstanding)
    credit_limit = float(customer.credit_limit or 0)
    debt_utilization = max(0, 100 - (outstanding / max(credit_limit, 1)) * 100) if credit_limit else 50.0

    # Payment trend (15%) — last 3 months payments vs prior 3 months
    d90 = today - timedelta(days=90)
    d180 = today - timedelta(days=180)
    recent = (
        db.query(func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.customer_id == customer_id, Payment.payment_date >= d90)
        .scalar()
    )
    prior = (
        db.query(func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.customer_id == customer_id, Payment.payment_date >= d180, Payment.payment_date < d90)
        .scalar()
    )
    recent, prior = float(recent), float(prior)
    if prior == 0 and recent == 0:
        payment_trend = 7.5
    elif recent > prior * 1.05:
        payment_trend = 15.0
    elif recent < prior * 0.95:
        payment_trend = 0.0
    else:
        payment_trend = 7.5

    # Promise fulfillment (5%)
    promise_counts = (
        db.query(PromiseToPay.status, func.count(PromiseToPay.id))
        .join(CollectionCase, CollectionCase.id == PromiseToPay.case_id)
        .filter(CollectionCase.customer_id == customer_id)
        .group_by(PromiseToPay.status)
        .all()
    )
    promise_map = dict(promise_counts)
    total_promises = sum(promise_map.values())
    kept = promise_map.get("kept", 0)
    promise_fulfillment = (kept / max(total_promises, 1)) * 100 if total_promises else 50.0

    # payment_trend above is already the 15%-weighted contribution (0-15 points)
    final_score = (
        0.35 * payment_consistency
        + 0.25 * avg_delay_score
        + 0.20 * debt_utilization
        + payment_trend  # already the 15%-weighted points (0-15)
        + 0.05 * promise_fulfillment
    )
    final_score = round(min(max(final_score, 0), 100), 1)

    factors = {
        "انتظام الدفع": round(payment_consistency, 1),
        "متوسط التأخير": round(avg_delay_score, 1),
        "استخدام الائتمان": round(debt_utilization, 1),
        "اتجاه الدفع": round(payment_trend / 15 * 100, 1),
        "الوفاء بالوعود": round(promise_fulfillment, 1),
    }

    existing = db.query(RiskScore).filter_by(customer_id=customer_id).one_or_none()
    if existing:
        existing.credit_score = final_score
        db.add(existing)
        db.commit()

    return {"score": final_score, "factors": factors}


def get_credit_score(db: Session, customer_id: uuid.UUID) -> dict:
    result = compute_credit_score(db, customer_id)
    label, color = _credit_label_color(result["score"])
    return {"score": result["score"], "label": label, "color": color, "factors": result["factors"]}
