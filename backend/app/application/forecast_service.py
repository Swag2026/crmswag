"""Statistical/rule-based collection forecasting (Prompt 5) — deliberately
no ML libraries, matching the same explainable-rules philosophy as
risk_service.py. See each function's docstring for the exact formula.
"""

import uuid
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.infrastructure.db.models import Customer, Invoice, Payment, PromiseToPay, CollectionCase, RiskScore


def forecast_monthly_collections(db: Session, months_ahead: int = 3) -> list[dict]:
    today = date.today()

    # Last 12 months of payment totals
    monthly_totals = []
    for i in range(11, -1, -1):
        m_start = today.replace(day=1) - relativedelta(months=i)
        m_end = m_start + relativedelta(months=1) - timedelta(days=1)
        amount = (
            db.query(func.coalesce(func.sum(Payment.amount), 0))
            .filter(Payment.state == "paid", Payment.payment_date >= m_start, Payment.payment_date <= m_end)
            .scalar()
        )
        monthly_totals.append({"month_start": m_start, "amount": float(amount)})

    def moving_avg_at(idx: int) -> float:
        window = monthly_totals[max(0, idx - 2) : idx + 1]
        return sum(m["amount"] for m in window) / len(window) if window else 0.0

    baseline = moving_avg_at(len(monthly_totals) - 1)

    results = []
    for i in range(1, months_ahead + 1):
        future_month_start = today.replace(day=1) + relativedelta(months=i)
        future_month_end = future_month_start + relativedelta(months=1) - timedelta(days=1)

        # Seasonality: compare to same month last year, if we have it
        same_month_last_year_start = future_month_start - relativedelta(years=1)
        same_month_last_year = next(
            (m["amount"] for m in monthly_totals if m["month_start"] == same_month_last_year_start), None
        )
        expected = baseline
        if same_month_last_year is not None and baseline > 0:
            if same_month_last_year > baseline:
                expected = baseline * 1.10
            elif same_month_last_year < baseline:
                expected = baseline * 0.90

        # Add expected collections from pending promises due within this month
        pending_promises = (
            db.query(func.coalesce(func.sum(PromiseToPay.promised_amount), 0))
            .filter(
                PromiseToPay.status == "pending",
                PromiseToPay.promised_date >= future_month_start,
                PromiseToPay.promised_date <= future_month_end,
            )
            .scalar()
        )
        expected += float(pending_promises)

        results.append(
            {
                "month": future_month_start.strftime("%Y-%m"),
                "expected_amount": round(expected, 2),
                "confidence_low": round(expected * 0.8, 2),
                "confidence_high": round(expected * 1.2, 2),
            }
        )
    return results


def forecast_customer_payment(db: Session, customer_id: uuid.UUID) -> dict:
    invoices_issued = db.query(func.count(Invoice.id)).filter(Invoice.customer_id == customer_id).scalar() or 0
    payments_made = db.query(func.count(Payment.id)).filter(Payment.customer_id == customer_id).scalar() or 0
    payment_ratio = payments_made / max(invoices_issued, 1)

    last_payment_date = db.query(func.max(Payment.payment_date)).filter(Payment.customer_id == customer_id).scalar()
    days_since_last_payment = (date.today() - last_payment_date).days if last_payment_date else 999

    risk_row = db.query(RiskScore).filter_by(customer_id=customer_id).one_or_none()
    risk_score = float(risk_row.risk_score) if risk_row else 50.0

    pending_promises = (
        db.query(PromiseToPay)
        .join(CollectionCase, CollectionCase.id == PromiseToPay.case_id)
        .filter(CollectionCase.customer_id == customer_id, PromiseToPay.status == "pending")
        .order_by(PromiseToPay.promised_date)
        .all()
    )

    probability = (payment_ratio * 0.5) + ((100 - risk_score) / 100 * 0.3) + (0.2 if pending_promises else 0)
    probability = min(max(probability * 100, 5), 95)

    expected_date = pending_promises[0].promised_date if pending_promises else (date.today() + timedelta(days=30))

    if probability >= 70:
        confidence = "high"
    elif probability >= 40:
        confidence = "medium"
    else:
        confidence = "low"

    return {
        "probability_of_payment": round(probability, 1),
        "expected_payment_date": expected_date.isoformat(),
        "confidence": confidence,
    }


def forecast_default_risk(db: Session) -> list[dict]:
    today = date.today()
    days_overdue_expr = func.max(func.coalesce(func.current_date() - Invoice.due_date, 0))
    rows = (
        db.query(Customer, func.sum(Invoice.amount_residual).label("overdue"), days_overdue_expr.label("days_overdue"))
        .join(Invoice, Invoice.customer_id == Customer.id)
        .filter(Invoice.amount_residual > 0, Invoice.due_date < today)
        .group_by(Customer.id)
        .all()
    )

    risk_map = {r.customer_id: float(r.default_probability) for r in db.query(RiskScore).all()}

    results = []
    for customer, overdue, days_overdue in rows:
        overdue = float(overdue or 0)
        default_probability = risk_map.get(customer.id)
        if default_probability is None:
            # Estimate from overdue ratio against credit limit as a fallback
            credit_limit = float(customer.credit_limit or 0)
            default_probability = min(round((overdue / max(credit_limit, 1)) * 100, 1), 99.0) if credit_limit else 50.0
        if default_probability > 70:
            results.append(
                {
                    "customer_id": str(customer.id),
                    "name": customer.name,
                    "default_probability": round(default_probability, 1),
                    "overdue_amount": round(overdue, 2),
                    "days_most_overdue": int(days_overdue or 0),
                }
            )
    return sorted(results, key=lambda r: r["default_probability"], reverse=True)
