"""Dashboard KPI aggregation.

Formulas (documented explicitly since "collection rate" and "DSO" have no
single universal definition):

- total_debt: sum(amount_residual) over unpaid invoices.
- total_overdue: same, restricted to invoices past due_date.
- collected_today / collected_this_month: sum(payments.amount) where
  state = 'paid' (only confirmed/reconciled payments count as collected).
- collection_rate_mtd: collected_this_month / invoiced_this_month * 100.
  This is an MTD "in vs out" ratio, not a cohort-collection rate — there is
  no month-start outstanding snapshot yet to compute a cohort rate; that
  becomes possible once daily balance snapshots exist (Phase 3+).
- dso: total_debt / (trailing 365-day invoiced total / 365). Classic
  "days sales outstanding" using trailing-twelve-months revenue.
"""

from datetime import date, timedelta

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.infrastructure.db.models import AppUser, Customer, Invoice, Payment


def dashboard_summary(db: Session) -> dict:
    today = date.today()
    month_start = today.replace(day=1)
    year_ago = today - timedelta(days=365)

    total_debt = db.query(func.coalesce(func.sum(Invoice.amount_residual), 0)).filter(Invoice.amount_residual > 0).scalar()

    total_overdue = (
        db.query(func.coalesce(func.sum(Invoice.amount_residual), 0))
        .filter(Invoice.amount_residual > 0, Invoice.due_date < today)
        .scalar()
    )

    collected_today = (
        db.query(func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.state == "paid", Payment.payment_date == today)
        .scalar()
    )

    collected_this_month = (
        db.query(func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.state == "paid", Payment.payment_date >= month_start)
        .scalar()
    )

    invoiced_this_month = (
        db.query(func.coalesce(func.sum(Invoice.amount_total), 0)).filter(Invoice.invoice_date >= month_start).scalar()
    )

    invoiced_trailing_year = (
        db.query(func.coalesce(func.sum(Invoice.amount_total), 0)).filter(Invoice.invoice_date >= year_ago).scalar()
    )

    overdue_customers = (
        db.query(func.count(func.distinct(Invoice.customer_id)))
        .filter(Invoice.amount_residual > 0, Invoice.due_date < today)
        .scalar()
    )

    outstanding_customers = (
        db.query(func.count(func.distinct(Invoice.customer_id))).filter(Invoice.amount_residual > 0).scalar()
    )

    regular_customers = max(outstanding_customers - overdue_customers, 0)

    collection_rate_mtd = float(collected_this_month) / float(invoiced_this_month) * 100 if invoiced_this_month else 0.0
    avg_daily_sales = float(invoiced_trailing_year) / 365 if invoiced_trailing_year else 0.0
    dso = float(total_debt) / avg_daily_sales if avg_daily_sales else 0.0

    return {
        "total_debt": float(total_debt),
        "total_overdue": float(total_overdue),
        "collected_today": float(collected_today),
        "collected_this_month": float(collected_this_month),
        "overdue_customers_count": overdue_customers,
        "regular_customers_count": regular_customers,
        "collection_rate_mtd_pct": round(collection_rate_mtd, 1),
        "dso_days": round(dso, 1),
        "as_of": today.isoformat(),
    }


def collection_trend(db: Session, days: int = 30) -> list[dict]:
    since = date.today() - timedelta(days=days)
    rows = (
        db.query(Payment.payment_date, func.sum(Payment.amount).label("amount"))
        .filter(Payment.state == "paid", Payment.payment_date >= since)
        .group_by(Payment.payment_date)
        .order_by(Payment.payment_date)
        .all()
    )
    return [{"date": r.payment_date.isoformat(), "amount": float(r.amount or 0)} for r in rows]


def top_debtors(db: Session, limit: int = 10) -> list[dict]:
    rows = (
        db.query(Customer.id, Customer.name, Customer.branch, func.sum(Invoice.amount_residual).label("balance"))
        .join(Invoice, Invoice.customer_id == Customer.id)
        .filter(Invoice.amount_residual > 0)
        .group_by(Customer.id)
        .order_by(func.sum(Invoice.amount_residual).desc())
        .limit(limit)
        .all()
    )
    return [{"customer_id": str(r.id), "name": r.name, "branch": r.branch, "balance": float(r.balance)} for r in rows]


# ---------------------------------------------------------------------------
# Extra widgets (Prompt 2)
# ---------------------------------------------------------------------------

from dateutil.relativedelta import relativedelta  # noqa: E402

from app.application.aging_service import BUCKETS, bucket_case  # noqa: E402
from app.infrastructure.db.models import Collector, CollectionCase  # noqa: E402


def collection_rate_widget(db: Session) -> dict:
    today = date.today()
    month_start = today.replace(day=1)
    collected = (
        db.query(func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.state == "paid", Payment.payment_date >= month_start)
        .scalar()
    )
    invoiced = (
        db.query(func.coalesce(func.sum(Invoice.amount_total), 0)).filter(Invoice.invoice_date >= month_start).scalar()
    )
    collected, invoiced = float(collected), float(invoiced)
    rate = (collected / invoiced * 100) if invoiced else 0.0
    return {"rate": round(rate, 1), "collected_this_month": collected, "invoiced_this_month": invoiced}


def customer_health_widget(db: Session) -> dict:
    today = date.today()
    defaulting = (
        db.query(func.count(func.distinct(Invoice.customer_id)))
        .filter(Invoice.amount_residual > 0, Invoice.due_date < today)
        .scalar()
    )
    with_balance = (
        db.query(func.count(func.distinct(Invoice.customer_id))).filter(Invoice.amount_residual > 0).scalar()
    )
    regular = max(with_balance - defaulting, 0)
    return {"defaulting": defaulting, "regular": regular}


def top_collectors_widget(db: Session) -> list[dict]:
    month_start = date.today().replace(day=1)
    rows = (
        db.query(
            AppUser.full_name.label("collector_name"),
            func.coalesce(func.sum(Payment.amount), 0).label("collected_amount"),
            func.count(func.distinct(CollectionCase.id)).label("case_count"),
        )
        .select_from(Collector)
        .join(AppUser, AppUser.id == Collector.app_user_id)
        .outerjoin(CollectionCase, CollectionCase.collector_id == Collector.id)
        .outerjoin(
            Payment,
            (Payment.customer_id == CollectionCase.customer_id) & (Payment.payment_date >= month_start) & (Payment.state == "paid"),
        )
        .group_by(AppUser.full_name)
        .order_by(func.coalesce(func.sum(Payment.amount), 0).desc())
        .limit(5)
        .all()
    )
    return [
        {"collector_name": r.collector_name, "collected_amount": float(r.collected_amount), "case_count": r.case_count}
        for r in rows
    ]


def region_summary_widget(db: Session) -> list[dict]:
    balance_col = func.coalesce(func.sum(Invoice.amount_residual), 0)
    overdue_col = func.coalesce(
        func.sum(case((Invoice.due_date < date.today(), Invoice.amount_residual), else_=0)), 0
    )
    rows = (
        db.query(Customer.city.label("region"), balance_col.label("total_debt"), overdue_col.label("overdue"))
        .join(Invoice, Invoice.customer_id == Customer.id)
        .filter(Invoice.amount_residual > 0, Customer.city.isnot(None))
        .group_by(Customer.city)
        .order_by(balance_col.desc())
        .limit(8)
        .all()
    )
    result = []
    for r in rows:
        total_debt = float(r.total_debt)
        overdue = float(r.overdue)
        collection_rate = round((1 - overdue / total_debt) * 100, 1) if total_debt else 0.0
        result.append({"region": r.region, "total_debt": total_debt, "collection_rate": collection_rate})
    return result


def outstanding_trend_widget(db: Session) -> list[dict]:
    today = date.today()
    points = []
    for i in range(5, -1, -1):
        month_end = (today.replace(day=1) - relativedelta(months=i - 1)) - timedelta(days=1) if i > 0 else today
        outstanding = (
            db.query(func.coalesce(func.sum(Invoice.amount_residual), 0))
            .filter(Invoice.amount_residual > 0, Invoice.invoice_date <= month_end)
            .scalar()
        )
        points.append({"month": month_end.strftime("%Y-%m"), "outstanding": float(outstanding)})
    return points


def daily_collection_widget(db: Session) -> list[dict]:
    since = date.today() - timedelta(days=30)
    rows = (
        db.query(Payment.payment_date, func.coalesce(func.sum(Payment.amount), 0).label("amount"))
        .filter(Payment.state == "paid", Payment.payment_date >= since)
        .group_by(Payment.payment_date)
        .order_by(Payment.payment_date)
        .all()
    )
    return [{"day": r.payment_date.isoformat(), "amount": float(r.amount)} for r in rows]


def collection_forecast_widget(db: Session) -> list[dict]:
    today = date.today()
    months = []
    for i in range(5, -1, -1):
        m_start = (today.replace(day=1) - relativedelta(months=i))
        m_end = m_start + relativedelta(months=1) - timedelta(days=1)
        amount = (
            db.query(func.coalesce(func.sum(Payment.amount), 0))
            .filter(Payment.state == "paid", Payment.payment_date >= m_start, Payment.payment_date <= m_end)
            .scalar()
        )
        months.append({"month": m_start.strftime("%Y-%m"), "amount": float(amount)})

    expected = sum(m["amount"] for m in months) / len(months) if months else 0.0
    result = []
    for m in months[-3:]:
        result.append({"month": m["month"], "actual": m["amount"], "expected": round(expected, 2), "forecast": None})
    for i in range(1, 4):
        future_month = (today.replace(day=1) + relativedelta(months=i)).strftime("%Y-%m")
        result.append({"month": future_month, "actual": None, "expected": round(expected, 2), "forecast": round(expected * 1.05, 2)})
    return result


def aging_donut_widget(db: Session) -> list[dict]:
    bucket_col = bucket_case()
    rows = (
        db.query(bucket_col, func.coalesce(func.sum(Invoice.amount_residual), 0).label("amount"))
        .filter(Invoice.amount_residual > 0)
        .group_by(bucket_col)
        .all()
    )
    amounts = {bucket: float(amount) for bucket, amount in rows}
    total = sum(amounts.values())
    labels = dict(BUCKETS)
    return [
        {
            "bucket": labels[code],
            "amount": round(amounts.get(code, 0.0), 2),
            "percentage": round((amounts.get(code, 0.0) / total * 100), 1) if total else 0.0,
        }
        for code, _ in BUCKETS
    ]
