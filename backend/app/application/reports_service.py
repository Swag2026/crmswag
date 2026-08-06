from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.application.aging_service import BUCKETS, bucket_case
from app.infrastructure.db.models import Collector, CollectionCase, Customer, Invoice

AGING_DETAIL_COLUMNS = [
    ("name", "العميل"),
    ("city", "المدينة"),
    ("branch", "الفرع"),
    ("account_owner_name", "مسؤول الحساب"),
] + [(code, label) for code, label in BUCKETS] + [("total", "الإجمالي")]

COLLECTION_CASES_COLUMNS = [
    ("customer_name", "العميل"),
    ("city", "المدينة"),
    ("branch", "الفرع"),
    ("status", "الحالة"),
    ("priority", "الأولوية"),
    ("collector_name", "المحصل"),
    ("balance_snapshot", "الرصيد"),
    ("opened_at", "تاريخ الفتح"),
]


def aging_detail_rows(db: Session) -> list[dict]:
    bucket_col = bucket_case()
    rows = (
        db.query(
            Customer.name,
            Customer.city,
            Customer.branch,
            Customer.account_owner_name,
            bucket_col,
            func.sum(Invoice.amount_residual).label("amount"),
        )
        .join(Invoice, Invoice.customer_id == Customer.id)
        .filter(Invoice.amount_residual > 0)
        .group_by(Customer.id, Customer.name, Customer.city, Customer.branch, Customer.account_owner_name, bucket_col)
        .all()
    )

    by_customer: dict[str, dict] = {}
    for name, city, branch, owner, bucket, amount in rows:
        key = name
        if key not in by_customer:
            by_customer[key] = {
                "name": name,
                "city": city,
                "branch": branch,
                "account_owner_name": owner,
                "total": 0.0,
                **{code: 0.0 for code, _ in BUCKETS},
            }
        by_customer[key][bucket] = round(float(amount or 0), 2)
        by_customer[key]["total"] = round(by_customer[key]["total"] + float(amount or 0), 2)

    return sorted(by_customer.values(), key=lambda r: r["total"], reverse=True)


def collection_cases_rows(db: Session, status: str | None = None) -> list[dict]:
    query = db.query(CollectionCase).options(
        joinedload(CollectionCase.customer), joinedload(CollectionCase.collector).joinedload(Collector.app_user)
    )
    if status:
        query = query.filter(CollectionCase.status == status)
    cases = query.order_by(CollectionCase.balance_snapshot.desc()).all()

    return [
        {
            "customer_name": c.customer.name,
            "city": c.customer.city,
            "branch": c.customer.branch,
            "status": c.status,
            "priority": c.priority,
            "collector_name": c.collector.app_user.full_name if c.collector else None,
            "balance_snapshot": float(c.balance_snapshot),
            "opened_at": c.opened_at.date() if c.opened_at else None,
        }
        for c in cases
    ]


# ---------------------------------------------------------------------------
# Power BI export & report scheduling (Prompt 7)
# ---------------------------------------------------------------------------

import csv  # noqa: E402
import io  # noqa: E402
import uuid  # noqa: E402
import zipfile  # noqa: E402

from app.infrastructure.db.models import Payment, ReportSchedule, RiskScore  # noqa: E402


def _write_csv(rows: list[dict], columns: list[str]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buf.getvalue()


def generate_powerbi_export(db: Session) -> bytes:
    zip_buffer = io.BytesIO()

    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        customers = db.query(Customer).all()
        customer_rows = [
            {
                "id": str(c.id),
                "odoo_partner_id": c.odoo_partner_id,
                "name": c.name,
                "city": c.city,
                "region": c.region,
                "branch": c.branch,
                "segment": c.segment,
                "credit_limit": float(c.credit_limit or 0),
                "is_active": c.is_active,
            }
            for c in customers
        ]
        zf.writestr(
            "customers.csv",
            _write_csv(customer_rows, ["id", "odoo_partner_id", "name", "city", "region", "branch", "segment", "credit_limit", "is_active"]),
        )

        invoices = db.query(Invoice).all()
        invoice_rows = [
            {
                "id": str(i.id),
                "customer_id": str(i.customer_id),
                "odoo_move_id": i.odoo_move_id,
                "reference": i.invoice_number,
                "invoice_date": i.invoice_date.isoformat() if i.invoice_date else None,
                "due_date": i.due_date.isoformat() if i.due_date else None,
                "amount_total": float(i.amount_total or 0),
                "amount_residual": float(i.amount_residual or 0),
                "state": i.payment_state,
            }
            for i in invoices
        ]
        zf.writestr(
            "invoices.csv",
            _write_csv(
                invoice_rows,
                ["id", "customer_id", "odoo_move_id", "reference", "invoice_date", "due_date", "amount_total", "amount_residual", "state"],
            ),
        )

        payments = db.query(Payment).all()
        payment_rows = [
            {
                "id": str(p.id),
                "customer_id": str(p.customer_id),
                "odoo_payment_id": p.odoo_payment_id,
                "payment_date": p.payment_date.isoformat() if p.payment_date else None,
                "amount": float(p.amount or 0),
                "method": p.method,
                "state": p.state,
            }
            for p in payments
        ]
        zf.writestr(
            "payments.csv",
            _write_csv(payment_rows, ["id", "customer_id", "odoo_payment_id", "payment_date", "amount", "method", "state"]),
        )

        aging_rows_raw = aging_detail_rows(db)
        bucket_codes = [code for code, _ in BUCKETS]
        customer_id_by_name = {c.name: str(c.id) for c in customers}
        aging_rows = [
            {
                "customer_id": customer_id_by_name.get(r["name"], ""),
                "customer_name": r["name"],
                "current": r.get("current", 0),
                "0_30": r.get("0-30", 0),
                "31_60": r.get("31-60", 0),
                "61_90": r.get("61-90", 0),
                "91_120": r.get("91-120", 0),
                "121_180": r.get("121-180", 0),
                "180_plus": r.get("180+", 0),
                "total": r.get("total", 0),
            }
            for r in aging_rows_raw
        ]
        zf.writestr(
            "aging.csv",
            _write_csv(
                aging_rows,
                ["customer_id", "customer_name", "current", "0_30", "31_60", "61_90", "91_120", "121_180", "180_plus", "total"],
            ),
        )

        cases = db.query(CollectionCase).all()
        case_rows = [
            {
                "id": str(c.id),
                "customer_id": str(c.customer_id),
                "collector_id": str(c.collector_id) if c.collector_id else "",
                "status": c.status,
                "priority": c.priority,
                "balance_snapshot": float(c.balance_snapshot or 0),
                "opened_at": c.opened_at.isoformat() if c.opened_at else None,
                "closed_at": c.closed_at.isoformat() if c.closed_at else None,
            }
            for c in cases
        ]
        zf.writestr(
            "collection_cases.csv",
            _write_csv(
                case_rows, ["id", "customer_id", "collector_id", "status", "priority", "balance_snapshot", "opened_at", "closed_at"]
            ),
        )

        risk_scores = db.query(RiskScore).all()
        risk_rows = [
            {
                "customer_id": str(r.customer_id),
                "risk_score": float(r.risk_score or 0),
                "credit_score": float(r.credit_score or 0),
                "risk_band": r.risk_band,
                "default_probability": float(r.default_probability or 0),
                "computed_at": r.computed_at.isoformat() if r.computed_at else None,
            }
            for r in risk_scores
        ]
        zf.writestr(
            "risk_scores.csv",
            _write_csv(risk_rows, ["customer_id", "risk_score", "credit_score", "risk_band", "default_probability", "computed_at"]),
        )

        readme = (
            "علاقات الملفات (Relationships):\n"
            "customers.id -> invoices.customer_id\n"
            "customers.id -> payments.customer_id\n"
            "customers.id -> aging.customer_id\n"
            "customers.id -> collection_cases.customer_id\n"
            "customers.id -> risk_scores.customer_id\n"
            "collection_cases.id -> collection_activities.case_id\n"
        )
        zf.writestr("README.txt", readme)

    return zip_buffer.getvalue()


def create_report_schedule(db: Session, report_type: str, frequency: str, recipients: str, format: str, user_id: uuid.UUID) -> ReportSchedule:
    schedule = ReportSchedule(
        report_type=report_type, frequency=frequency, recipients=recipients, format=format, created_by_id=user_id
    )
    db.add(schedule)
    db.commit()
    db.refresh(schedule)
    return schedule


def list_report_schedules(db: Session) -> list[dict]:
    rows = db.query(ReportSchedule).filter_by(is_active=True).order_by(ReportSchedule.created_at.desc()).all()
    return [
        {
            "id": str(r.id),
            "report_type": r.report_type,
            "frequency": r.frequency,
            "recipients": r.recipients,
            "format": r.format,
            "is_active": r.is_active,
            "created_at": r.created_at.isoformat(),
            "last_run_at": r.last_run_at.isoformat() if r.last_run_at else None,
        }
        for r in rows
    ]
