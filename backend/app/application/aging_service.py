"""Aging bucket computation: 0-30, 31-60, 61-90, 91-120, 121-180, 180+.

Only unpaid balances (amount_residual > 0) count. Age is measured in days
past due_date as of today; invoices not yet due fall in a separate
"current" bucket so aging totals always reconcile with total outstanding.
"""

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.infrastructure.db.models import Invoice

BUCKETS = [
    # Labels use Western digits deliberately: Arabic-Indic numeral ranges
    # (e.g. "٣١-٦٠") get visually reordered by the bidi algorithm inside
    # RTL text/canvas (renders as "٦٠-٣١"), which is wrong and confusing.
    ("current", "غير مستحق بعد"),
    ("0-30", "0-30 يوم"),
    ("31-60", "31-60 يوم"),
    ("61-90", "61-90 يوم"),
    ("91-120", "91-120 يوم"),
    ("121-180", "121-180 يوم"),
    ("180+", "أكثر من 180 يوم"),
]


def bucket_case():
    # func.current_date() - Invoice.due_date evaluates as an integer day-count in PostgreSQL.
    days_overdue = func.coalesce(func.current_date() - Invoice.due_date, 0)
    return case(
        (Invoice.due_date.is_(None), "current"),
        (days_overdue <= 0, "current"),
        (days_overdue <= 30, "0-30"),
        (days_overdue <= 60, "31-60"),
        (days_overdue <= 90, "61-90"),
        (days_overdue <= 120, "91-120"),
        (days_overdue <= 180, "121-180"),
        else_="180+",
    ).label("bucket")


def _format(rows) -> list[dict]:
    totals = {r.bucket: {"amount": float(r.amount or 0), "invoice_count": r.invoice_count} for r in rows}
    return [
        {"bucket": code, "label": label, "amount": totals.get(code, {}).get("amount", 0.0), "invoice_count": totals.get(code, {}).get("invoice_count", 0)}
        for code, label in BUCKETS
    ]


def aging_summary(db: Session) -> list[dict]:
    bucket_col = bucket_case()
    rows = (
        db.query(bucket_col, func.sum(Invoice.amount_residual).label("amount"), func.count(Invoice.id).label("invoice_count"))
        .filter(Invoice.amount_residual > 0)
        .group_by(bucket_col)
        .all()
    )
    return _format(rows)


def customer_aging(db: Session, customer_id) -> list[dict]:
    bucket_col = bucket_case()
    rows = (
        db.query(bucket_col, func.sum(Invoice.amount_residual).label("amount"), func.count(Invoice.id).label("invoice_count"))
        .filter(Invoice.amount_residual > 0, Invoice.customer_id == customer_id)
        .group_by(bucket_col)
        .all()
    )
    return _format(rows)
