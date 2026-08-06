import uuid
from datetime import datetime, date

from sqlalchemy import (
    ForeignKey,
    String,
    Numeric,
    Date,
    DateTime,
    Boolean,
    Table,
    Column,
    Text,
    UniqueConstraint,
    Index,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.infrastructure.db.base import Base


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


# ---------------------------------------------------------------------------
# RBAC
# ---------------------------------------------------------------------------

user_roles = Table(
    "user_roles",
    Base.metadata,
    Column("user_id", UUID(as_uuid=True), ForeignKey("app_users.id", ondelete="CASCADE"), primary_key=True),
    Column("role_id", UUID(as_uuid=True), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
)

role_permissions = Table(
    "role_permissions",
    Base.metadata,
    Column("role_id", UUID(as_uuid=True), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    Column("permission_id", UUID(as_uuid=True), ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True),
)


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)

    permissions: Mapped[list["Permission"]] = relationship(secondary=role_permissions, back_populates="roles")
    users: Mapped[list["AppUser"]] = relationship(secondary=user_roles, back_populates="roles")


class Permission(Base):
    __tablename__ = "permissions"

    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)  # e.g. "customers:view_financial"
    description: Mapped[str | None] = mapped_column(Text)

    roles: Mapped[list["Role"]] = relationship(secondary=role_permissions, back_populates="permissions")


class AppUser(Base):
    __tablename__ = "app_users"

    id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    roles: Mapped[list["Role"]] = relationship(secondary=user_roles, back_populates="users")


# ---------------------------------------------------------------------------
# Odoo-synced entities (read cache)
# ---------------------------------------------------------------------------


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[uuid.UUID] = uuid_pk()
    odoo_partner_id: Mapped[int] = mapped_column(nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    city: Mapped[str | None] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(40))
    mobile: Mapped[str | None] = mapped_column(String(40))
    branch: Mapped[str | None] = mapped_column(String(150))  # from Odoo Sales Team (team_id)
    segment: Mapped[str | None] = mapped_column(String(150))  # from res.partner.category tags (joined)
    account_owner_odoo_id: Mapped[int | None] = mapped_column()
    account_owner_name: Mapped[str | None] = mapped_column(String(200))
    credit_limit: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    region: Mapped[str | None] = mapped_column(String(150))  # derived Saudi region — see region_service.py
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    odoo_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    invoices: Mapped[list["Invoice"]] = relationship(back_populates="customer")
    payments: Mapped[list["Payment"]] = relationship(back_populates="customer")

    __table_args__ = (
        UniqueConstraint("odoo_partner_id", name="uq_customers_odoo_partner_id"),
        Index("ix_customers_branch", "branch"),
        Index("ix_customers_segment", "segment"),
    )


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[uuid.UUID] = uuid_pk()
    odoo_move_id: Mapped[int] = mapped_column(nullable=False, index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    invoice_number: Mapped[str] = mapped_column(String(80))
    invoice_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date, index=True)
    amount_total: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    tax_amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    amount_residual: Mapped[float] = mapped_column(Numeric(14, 2), default=0, index=True)
    payment_state: Mapped[str | None] = mapped_column(String(30))
    currency: Mapped[str | None] = mapped_column(String(10))
    branch: Mapped[str | None] = mapped_column(String(150))  # invoice's Sales Team — populated on 100% of invoices, unlike res.partner.team_id
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    customer: Mapped["Customer"] = relationship(back_populates="invoices")

    __table_args__ = (UniqueConstraint("odoo_move_id", name="uq_invoices_odoo_move_id"),)


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[uuid.UUID] = uuid_pk()
    odoo_payment_id: Mapped[int] = mapped_column(nullable=False, index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    reference: Mapped[str | None] = mapped_column(String(120))
    payment_date: Mapped[date | None] = mapped_column(Date, index=True)
    amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    method: Mapped[str | None] = mapped_column(String(150))
    journal: Mapped[str | None] = mapped_column(String(150))
    state: Mapped[str | None] = mapped_column(String(30))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    customer: Mapped["Customer"] = relationship(back_populates="payments")

    __table_args__ = (UniqueConstraint("odoo_payment_id", name="uq_payments_odoo_payment_id"),)


class SyncLog(Base):
    __tablename__ = "sync_logs"

    id: Mapped[uuid.UUID] = uuid_pk()
    entity: Mapped[str] = mapped_column(String(50))  # customers | invoices | payments
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    records_synced: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(20), default="running")  # running | success | failed
    error_message: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------------------
# Collection workflow (native — no Odoo equivalent)
# ---------------------------------------------------------------------------


class Collector(Base):
    __tablename__ = "collectors"

    id: Mapped[uuid.UUID] = uuid_pk()
    app_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_users.id", ondelete="CASCADE"), unique=True)
    branch: Mapped[str | None] = mapped_column(String(150))
    monthly_target: Mapped[float] = mapped_column(Numeric(14, 2), default=0)

    app_user: Mapped["AppUser"] = relationship()
    cases: Mapped[list["CollectionCase"]] = relationship(back_populates="collector")


class CollectionCase(Base):
    __tablename__ = "collection_cases"

    id: Mapped[uuid.UUID] = uuid_pk()
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    collector_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("collectors.id", ondelete="SET NULL"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)
    priority: Mapped[str] = mapped_column(String(10), default="medium")  # low | medium | high
    balance_snapshot: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    customer: Mapped["Customer"] = relationship()
    collector: Mapped["Collector | None"] = relationship(back_populates="cases")
    activities: Mapped[list["CollectionActivity"]] = relationship(back_populates="case", order_by="CollectionActivity.created_at.desc()")
    promises: Mapped[list["PromiseToPay"]] = relationship(back_populates="case", order_by="PromiseToPay.created_at.desc()")
    status_logs: Mapped[list["CaseStatusLog"]] = relationship(back_populates="case", order_by="CaseStatusLog.changed_at.desc()")
    payment_plans: Mapped[list["PaymentPlan"]] = relationship(back_populates="case")


class CollectionActivity(Base):
    __tablename__ = "collection_activities"

    id: Mapped[uuid.UUID] = uuid_pk()
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("collection_cases.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(20))  # call | visit | email | sms | note | meeting
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    case: Mapped["CollectionCase"] = relationship(back_populates="activities")
    created_by: Mapped["AppUser | None"] = relationship()


class PromiseToPay(Base):
    __tablename__ = "promises_to_pay"

    id: Mapped[uuid.UUID] = uuid_pk()
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("collection_cases.id", ondelete="CASCADE"), index=True)
    promised_amount: Mapped[float] = mapped_column(Numeric(14, 2))
    promised_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | kept | broken
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    case: Mapped["CollectionCase"] = relationship(back_populates="promises")
    created_by: Mapped["AppUser | None"] = relationship()


class PaymentPlan(Base):
    __tablename__ = "payment_plans"

    id: Mapped[uuid.UUID] = uuid_pk()
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("collection_cases.id", ondelete="CASCADE"), index=True)
    total_amount: Mapped[float] = mapped_column(Numeric(14, 2))
    installment_count: Mapped[int] = mapped_column(default=1)
    start_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | completed | cancelled

    case: Mapped["CollectionCase"] = relationship(back_populates="payment_plans")
    installments: Mapped[list["Installment"]] = relationship(back_populates="plan", order_by="Installment.due_date")


class Installment(Base):
    __tablename__ = "payment_plan_installments"

    id: Mapped[uuid.UUID] = uuid_pk()
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payment_plans.id", ondelete="CASCADE"), index=True)
    due_date: Mapped[date] = mapped_column(Date)
    amount: Mapped[float] = mapped_column(Numeric(14, 2))
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | paid | overdue

    plan: Mapped["PaymentPlan"] = relationship(back_populates="installments")


class CaseStatusLog(Base):
    __tablename__ = "case_status_logs"

    id: Mapped[uuid.UUID] = uuid_pk()
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("collection_cases.id", ondelete="CASCADE"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(Text)
    changed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_users.id", ondelete="SET NULL"))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    case: Mapped["CollectionCase"] = relationship(back_populates="status_logs")
    changed_by: Mapped["AppUser | None"] = relationship()


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_users.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(20))  # in_app | email
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("collection_cases.id", ondelete="SET NULL"))
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | sent | failed
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped["AppUser"] = relationship()
    case: Mapped["CollectionCase | None"] = relationship()


class RiskScore(Base):
    """Explainable, rule-based risk assessment — NOT a trained ML model.
    No historical default/write-off data exists yet to train one (see
    README). `factors` stores the raw inputs behind the score so a manager
    can see exactly why a customer landed in a given band, not just a
    number."""

    __tablename__ = "risk_scores"

    id: Mapped[uuid.UUID] = uuid_pk()
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), unique=True, index=True)
    payment_score: Mapped[float] = mapped_column(Numeric(5, 1))  # 0-100, higher = better payer
    risk_score: Mapped[float] = mapped_column(Numeric(5, 1))  # 0-100, higher = riskier
    default_probability: Mapped[float] = mapped_column(Numeric(5, 2))  # 0-100 %
    risk_band: Mapped[str] = mapped_column(String(10))  # low | medium | high | critical
    factors: Mapped[dict] = mapped_column(JSONB)
    credit_score: Mapped[float] = mapped_column(Numeric(5, 1), default=50.0)  # 0-100, higher = better creditworthiness (distinct from risk_score)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    customer: Mapped["Customer"] = relationship()


class AuditLog(Base):
    """System-wide audit trail — separate from CaseStatusLog (which is
    domain history for a single case). This covers security-relevant
    events across the whole app: auth, permission denials, and changes to
    sensitive settings (targets, exports). Append-only by convention:
    nothing in the codebase updates or deletes rows here."""

    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_users.id", ondelete="SET NULL"), index=True)
    user_email: Mapped[str | None] = mapped_column(String(255))  # denormalized so history survives if the user is later deleted
    action: Mapped[str] = mapped_column(String(50), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(50))
    entity_id: Mapped[str | None] = mapped_column(String(50))
    details: Mapped[dict | None] = mapped_column(JSONB)
    ip_address: Mapped[str | None] = mapped_column(String(45))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


# ---------------------------------------------------------------------------
# Reports & search extensions (Prompt 7 / Prompt 9)
# ---------------------------------------------------------------------------


class ReportSchedule(Base):
    __tablename__ = "report_schedules"

    id: Mapped[uuid.UUID] = uuid_pk()
    report_type: Mapped[str] = mapped_column(String(50))
    frequency: Mapped[str] = mapped_column(String(20))  # daily | weekly | monthly
    recipients: Mapped[str] = mapped_column(Text)  # comma-separated emails
    format: Mapped[str] = mapped_column(String(10))  # pdf | excel | csv
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_by: Mapped["AppUser | None"] = relationship()


class SavedSearch(Base):
    __tablename__ = "saved_searches"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    filters: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped["AppUser"] = relationship()
