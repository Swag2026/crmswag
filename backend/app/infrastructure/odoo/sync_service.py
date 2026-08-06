"""Pulls customers/invoices/payments from Odoo into the local read-cache tables.

Business/API layers never call this directly against Odoo — they only ever
read from the local Customer/Invoice/Payment tables. This is the one place
that bridges the two.
"""

import logging
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.infrastructure.db.models import Customer, Invoice, Payment, SyncLog
from app.infrastructure.odoo.client import OdooClient

logger = logging.getLogger(__name__)


def _m2o_name(value) -> str | None:
    """Odoo many2one fields come back as [id, "name"] or False."""
    return value[1] if value else None


def _str(value) -> str | None:
    """Odoo returns False (not null/empty-string) for unset Char fields."""
    return value or None


def _m2o_id(value) -> int | None:
    return value[0] if value else None


def _parse_date(value):
    return datetime.strptime(value, "%Y-%m-%d").date() if value else None


def _log_start(db: Session, entity: str) -> SyncLog:
    log = SyncLog(entity=entity, status="running")
    db.add(log)
    db.commit()
    db.refresh(log)
    return log


def _log_finish(db: Session, log: SyncLog, records: int, error: str | None = None) -> None:
    log.finished_at = datetime.utcnow()
    log.records_synced = records
    log.status = "failed" if error else "success"
    log.error_message = error
    db.add(log)
    db.commit()


def _category_name_map(client: OdooClient) -> dict[int, str]:
    categories = client.search_read("res.partner.category", [], ["id", "name"])
    return {c["id"]: c["name"] for c in categories}


def sync_customers(db: Session, client: OdooClient, batch_size: int) -> int:
    log = _log_start(db, "customers")
    total = 0
    try:
        cat_map = _category_name_map(client)
        fields = ["name", "city", "phone", "mobile", "user_id", "category_id", "credit_limit", "active", "create_date"]
        for batch in client.iter_all("res.partner", [["customer_rank", ">", 0]], fields, batch_size, order="id asc"):
            for rec in batch:
                existing = db.query(Customer).filter_by(odoo_partner_id=rec["id"]).one_or_none()
                segment = ", ".join(cat_map.get(cid, "") for cid in rec.get("category_id") or []) or None
                values = dict(
                    odoo_partner_id=rec["id"],
                    name=rec["name"],
                    city=_str(rec.get("city")),
                    phone=_str(rec.get("phone")),
                    mobile=_str(rec.get("mobile")),
                    # branch is NOT set here: res.partner.team_id is populated on 0% of
                    # customers in this Odoo instance. It's backfilled from invoices
                    # (100% populated there) by backfill_customer_branches() below.
                    segment=segment,
                    account_owner_odoo_id=_m2o_id(rec.get("user_id")),
                    account_owner_name=_m2o_name(rec.get("user_id")),
                    credit_limit=rec.get("credit_limit") or 0,
                    is_active=bool(rec.get("active", True)),
                    odoo_created_at=datetime.strptime(rec["create_date"], "%Y-%m-%d %H:%M:%S") if rec.get("create_date") else None,
                    synced_at=datetime.utcnow(),
                )
                if existing:
                    for k, v in values.items():
                        setattr(existing, k, v)
                else:
                    db.add(Customer(**values))
                total += 1
            db.commit()
        _log_finish(db, log, total)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        _log_finish(db, log, total, error=str(exc))
        raise
    return total


def sync_invoices(db: Session, client: OdooClient, batch_size: int) -> tuple[int, int]:
    log = _log_start(db, "invoices")
    total, skipped = 0, 0
    try:
        fields = [
            "name", "invoice_date", "invoice_date_due", "amount_total",
            "amount_tax", "amount_residual", "payment_state", "currency_id", "partner_id", "team_id",
        ]
        domain = [["move_type", "=", "out_invoice"], ["state", "=", "posted"]]
        for batch in client.iter_all("account.move", domain, fields, batch_size, order="id asc"):
            for rec in batch:
                partner_odoo_id = _m2o_id(rec.get("partner_id"))
                customer = db.query(Customer).filter_by(odoo_partner_id=partner_odoo_id).one_or_none() if partner_odoo_id else None
                if not customer:
                    skipped += 1
                    continue
                existing = db.query(Invoice).filter_by(odoo_move_id=rec["id"]).one_or_none()
                values = dict(
                    odoo_move_id=rec["id"],
                    customer_id=customer.id,
                    invoice_number=rec.get("name") or "",
                    invoice_date=_parse_date(rec.get("invoice_date")),
                    due_date=_parse_date(rec.get("invoice_date_due")),
                    amount_total=rec.get("amount_total") or 0,
                    tax_amount=rec.get("amount_tax") or 0,
                    amount_residual=rec.get("amount_residual") or 0,
                    payment_state=rec.get("payment_state"),
                    currency=_m2o_name(rec.get("currency_id")),
                    branch=_m2o_name(rec.get("team_id")),
                    synced_at=datetime.utcnow(),
                )
                if existing:
                    for k, v in values.items():
                        setattr(existing, k, v)
                else:
                    db.add(Invoice(**values))
                total += 1
            db.commit()
        _log_finish(db, log, total, error=(f"skipped {skipped} invoices with unknown customer" if skipped else None))
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        _log_finish(db, log, total, error=str(exc))
        raise
    return total, skipped


def sync_payments(db: Session, client: OdooClient, batch_size: int) -> tuple[int, int]:
    log = _log_start(db, "payments")
    total, skipped = 0, 0
    try:
        fields = ["name", "date", "amount", "payment_method_line_id", "journal_id", "partner_id", "state"]
        for batch in client.iter_all("account.payment", [], fields, batch_size, order="id asc"):
            for rec in batch:
                partner_odoo_id = _m2o_id(rec.get("partner_id"))
                customer = db.query(Customer).filter_by(odoo_partner_id=partner_odoo_id).one_or_none() if partner_odoo_id else None
                if not customer:
                    skipped += 1
                    continue
                existing = db.query(Payment).filter_by(odoo_payment_id=rec["id"]).one_or_none()
                values = dict(
                    odoo_payment_id=rec["id"],
                    customer_id=customer.id,
                    reference=rec.get("name"),
                    payment_date=_parse_date(rec.get("date")),
                    amount=rec.get("amount") or 0,
                    method=_m2o_name(rec.get("payment_method_line_id")),
                    journal=_m2o_name(rec.get("journal_id")),
                    state=rec.get("state"),
                    synced_at=datetime.utcnow(),
                )
                if existing:
                    for k, v in values.items():
                        setattr(existing, k, v)
                else:
                    db.add(Payment(**values))
                total += 1
            db.commit()
        _log_finish(db, log, total, error=(f"skipped {skipped} payments with unknown customer" if skipped else None))
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        _log_finish(db, log, total, error=str(exc))
        raise
    return total, skipped


def backfill_customer_branches(db: Session) -> int:
    """res.partner.team_id is empty for every customer in this Odoo instance,
    but account.move.team_id is set on every invoice. Derive each customer's
    branch as the most common branch across their own invoices."""
    from sqlalchemy import func

    rows = (
        db.query(Invoice.customer_id, Invoice.branch, func.count(Invoice.id).label("n"))
        .filter(Invoice.branch.isnot(None))
        .group_by(Invoice.customer_id, Invoice.branch)
        .all()
    )
    best_branch: dict = {}
    best_count: dict = {}
    for customer_id, branch, n in rows:
        if n > best_count.get(customer_id, 0):
            best_count[customer_id] = n
            best_branch[customer_id] = branch

    updated = 0
    for customer_id, branch in best_branch.items():
        db.query(Customer).filter_by(id=customer_id).update({"branch": branch})
        updated += 1
    db.commit()
    return updated


def run_full_sync(db: Session) -> dict:
    settings = get_settings()
    client = OdooClient()
    customers = sync_customers(db, client, settings.sync_batch_size)
    invoices, inv_skipped = sync_invoices(db, client, settings.sync_batch_size)
    payments, pay_skipped = sync_payments(db, client, settings.sync_batch_size)
    branches_updated = backfill_customer_branches(db)
    result = {
        "customers": customers,
        "invoices": invoices,
        "invoices_skipped": inv_skipped,
        "payments": payments,
        "payments_skipped": pay_skipped,
        "customer_branches_backfilled": branches_updated,
    }
    logger.info("full sync complete: %s", result)
    return result
