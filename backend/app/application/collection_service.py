import uuid
from datetime import date, datetime

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.application.notification_service import create_in_app
from app.domain.collection import TRANSITIONS, assert_valid_transition
from app.infrastructure.db.models import (
    AppUser,
    CaseStatusLog,
    Collector,
    CollectionActivity,
    CollectionCase,
    Customer,
    Invoice,
    Payment,
    PromiseToPay,
    Role,
)


def list_cases(
    db: Session,
    status: str | None,
    collector_id: uuid.UUID | None,
    only_collector_id: uuid.UUID | None,
    page: int,
    page_size: int,
    customer_id: uuid.UUID | None = None,
) -> dict:
    """`only_collector_id` restricts results to that collector's own cases
    (used to scope collectors to their own portfolio)."""
    query = db.query(CollectionCase).options(joinedload(CollectionCase.customer), joinedload(CollectionCase.collector))
    if status:
        query = query.filter(CollectionCase.status == status)
    if collector_id:
        query = query.filter(CollectionCase.collector_id == collector_id)
    if only_collector_id:
        query = query.filter(CollectionCase.collector_id == only_collector_id)
    if customer_id:
        query = query.filter(CollectionCase.customer_id == customer_id)

    total = query.count()
    rows = (
        query.order_by(CollectionCase.balance_snapshot.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    items = [
        {
            "id": str(c.id),
            "customer_id": str(c.customer_id),
            "customer_name": c.customer.name,
            "status": c.status,
            "priority": c.priority,
            "balance_snapshot": float(c.balance_snapshot),
            "collector_name": c.collector.app_user.full_name if c.collector else None,
            "opened_at": c.opened_at.isoformat(),
        }
        for c in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def case_detail(db: Session, case_id: uuid.UUID) -> dict | None:
    case = (
        db.query(CollectionCase)
        .options(joinedload(CollectionCase.customer), joinedload(CollectionCase.collector).joinedload(Collector.app_user))
        .filter_by(id=case_id)
        .one_or_none()
    )
    if not case:
        return None

    timeline: list[dict] = []
    for a in case.activities:
        timeline.append(
            {
                "kind": "activity",
                "at": a.created_at.isoformat(),
                "type": a.type,
                "outcome": a.outcome,
                "notes": a.notes,
                "by": a.created_by.full_name if a.created_by else None,
            }
        )
    for p in case.promises:
        timeline.append(
            {
                "kind": "promise",
                "at": p.created_at.isoformat(),
                "promised_amount": float(p.promised_amount),
                "promised_date": p.promised_date.isoformat(),
                "status": p.status,
                "by": p.created_by.full_name if p.created_by else None,
            }
        )
    for s in case.status_logs:
        timeline.append(
            {
                "kind": "status_change",
                "at": s.changed_at.isoformat(),
                "from_status": s.from_status,
                "to_status": s.to_status,
                "reason": s.reason,
                "by": s.changed_by.full_name if s.changed_by else None,
            }
        )
    timeline.sort(key=lambda x: x["at"], reverse=True)

    return {
        "id": str(case.id),
        "status": case.status,
        "priority": case.priority,
        "balance_snapshot": float(case.balance_snapshot),
        "opened_at": case.opened_at.isoformat(),
        "closed_at": case.closed_at.isoformat() if case.closed_at else None,
        "customer": {
            "id": str(case.customer.id),
            "name": case.customer.name,
            "city": case.customer.city,
            "branch": case.customer.branch,
        },
        "collector": {"id": str(case.collector.id), "name": case.collector.app_user.full_name} if case.collector else None,
        "timeline": timeline,
    }


def assign_collector(db: Session, case_id: uuid.UUID, collector_id: uuid.UUID, actor: AppUser) -> None:
    case = db.query(CollectionCase).options(joinedload(CollectionCase.customer)).filter_by(id=case_id).one()
    case.collector_id = collector_id
    if case.status == "new":
        _apply_transition(db, case, "assigned", actor, reason="تعيين محصل")
    db.commit()

    collector = db.query(Collector).filter_by(id=collector_id).one()
    create_in_app(
        db,
        collector.app_user_id,
        "تم تعيينك على حالة تحصيل جديدة",
        f"تم تعيينك لمتابعة تحصيل العميل \"{case.customer.name}\" برصيد {float(case.balance_snapshot):,.2f} ر.س",
        case_id=case.id,
    )


def transition_status(db: Session, case_id: uuid.UUID, target_status: str, reason: str | None, actor: AppUser) -> None:
    case = db.query(CollectionCase).filter_by(id=case_id).one()
    assert_valid_transition(case.status, target_status)
    _apply_transition(db, case, target_status, actor, reason)
    db.commit()


def _apply_transition(db: Session, case: CollectionCase, target_status: str, actor: AppUser, reason: str | None) -> None:
    log = CaseStatusLog(case_id=case.id, from_status=case.status, to_status=target_status, reason=reason, changed_by_id=actor.id)
    case.status = target_status
    if target_status == "closed":
        case.closed_at = datetime.utcnow()
    db.add(log)
    db.add(case)
    if target_status == "escalated":
        db.flush()  # ensure case.customer is loadable and log id assigned before notifying
        _notify_managers_of_escalation(db, case, reason)


def _notify_managers_of_escalation(db: Session, case: CollectionCase, reason: str | None) -> None:
    customer_name = case.customer.name if case.customer else ""
    managers = (
        db.query(AppUser)
        .join(AppUser.roles)
        .filter(Role.code.in_(["admin", "collection_manager"]))
        .distinct()
        .all()
    )
    for manager in managers:
        create_in_app(
            db,
            manager.id,
            "حالة تحصيل مصعّدة",
            f"تم تصعيد حالة العميل \"{customer_name}\" برصيد {float(case.balance_snapshot):,.2f} ر.س"
            + (f" — السبب: {reason}" if reason else ""),
            case_id=case.id,
        )


def log_activity(
    db: Session,
    case_id: uuid.UUID,
    type_: str,
    notes: str | None,
    outcome: str | None,
    actor: AppUser,
) -> None:
    activity = CollectionActivity(
        case_id=case_id, type=type_, notes=notes, outcome=outcome, completed_at=datetime.utcnow(), created_by_id=actor.id
    )
    db.add(activity)
    db.commit()


def record_promise(db: Session, case_id: uuid.UUID, amount: float, promised_date: date, actor: AppUser) -> None:
    promise = PromiseToPay(case_id=case_id, promised_amount=amount, promised_date=promised_date, created_by_id=actor.id)
    db.add(promise)
    case = db.query(CollectionCase).filter_by(id=case_id).one()
    if case.status in {"reminder_sent", "escalated", "partial_payment"}:
        _apply_transition(db, case, "promise_to_pay", actor, reason="تسجيل وعد بالسداد")
    db.commit()


def list_collectors(db: Session) -> list[dict]:
    rows = db.query(Collector).options(joinedload(Collector.app_user)).all()
    return [
        {"id": str(c.id), "name": c.app_user.full_name, "branch": c.branch, "monthly_target": float(c.monthly_target)}
        for c in rows
    ]


def update_collector_target(db: Session, collector_id: uuid.UUID, monthly_target: float) -> None:
    collector = db.query(Collector).filter_by(id=collector_id).one()
    collector.monthly_target = monthly_target
    db.commit()


def collector_leaderboard(db: Session) -> list[dict]:
    collectors = db.query(Collector).options(joinedload(Collector.app_user)).all()
    ranked = [collector_performance(db, c.id) for c in collectors]
    ranked.sort(key=lambda r: r["achievement_pct"], reverse=True)
    for i, r in enumerate(ranked, start=1):
        r["rank"] = i
    return ranked


def collector_performance(db: Session, collector_id: uuid.UUID) -> dict | None:
    collector = db.query(Collector).options(joinedload(Collector.app_user)).filter_by(id=collector_id).one_or_none()
    if not collector:
        return None

    cases_q = db.query(CollectionCase).filter_by(collector_id=collector_id)
    total_cases = cases_q.count()
    closed_cases = cases_q.filter(CollectionCase.status == "closed").count()
    open_balance = db.query(func.coalesce(func.sum(CollectionCase.balance_snapshot), 0)).filter(
        CollectionCase.collector_id == collector_id, CollectionCase.status != "closed"
    ).scalar()

    customer_ids = [c.customer_id for c in cases_q.all()]
    collected_total = (
        db.query(func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.customer_id.in_(customer_ids), Payment.state == "paid")
        .scalar()
        if customer_ids
        else 0
    )

    # achievement_pct compares against monthly_target, so it must use this month's
    # collections specifically — using collected_total (all-time) here would produce
    # meaningless percentages like 11000%+ once payment history spans many months.
    month_start = date.today().replace(day=1)
    collected_this_month = (
        db.query(func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.customer_id.in_(customer_ids), Payment.state == "paid", Payment.payment_date >= month_start)
        .scalar()
        if customer_ids
        else 0
    )

    activities_count = (
        db.query(func.count(CollectionActivity.id))
        .join(CollectionCase, CollectionCase.id == CollectionActivity.case_id)
        .filter(CollectionCase.collector_id == collector_id)
        .scalar()
    )

    achievement_pct = (float(collected_this_month) / float(collector.monthly_target) * 100) if collector.monthly_target else 0.0

    return {
        "id": str(collector.id),
        "name": collector.app_user.full_name,
        "branch": collector.branch,
        "monthly_target": float(collector.monthly_target),
        "total_cases": total_cases,
        "closed_cases": closed_cases,
        "open_balance": float(open_balance),
        "collected_total": float(collected_total),
        "collected_this_month": float(collected_this_month),
        "activities_count": activities_count,
        "achievement_pct": round(achievement_pct, 1),
    }


def check_broken_promises(db: Session) -> int:
    """Daily follow-up: any pending promise whose date has passed without
    the case reaching 'paid' is broken. Marks it, escalates the case (if
    that's a legal transition from its current status), and notifies the
    collector. Run daily via the /internal/cron/check-promises endpoint
    (Vercel Cron in production, or `manage.py check_promises` locally).
    """
    today = date.today()
    system_actor = db.query(AppUser).filter(AppUser.email == "system@debt-crm.local").one_or_none()
    if not system_actor:
        system_actor = AppUser(email="system@debt-crm.local", full_name="النظام", password_hash="!", is_active=False)
        db.add(system_actor)
        db.flush()

    overdue_promises = (
        db.query(PromiseToPay)
        .join(CollectionCase, CollectionCase.id == PromiseToPay.case_id)
        .filter(PromiseToPay.status == "pending", PromiseToPay.promised_date < today, CollectionCase.status != "paid")
        .all()
    )

    broken = 0
    for promise in overdue_promises:
        promise.status = "broken"
        db.add(promise)
        case = db.query(CollectionCase).options(joinedload(CollectionCase.customer)).filter_by(id=promise.case_id).one()
        if "escalated" in TRANSITIONS.get(case.status, set()):
            _apply_transition(db, case, "escalated", system_actor, reason="كسر وعد بالسداد")
        if case.collector:
            create_in_app(
                db,
                case.collector.app_user_id,
                "وعد بالسداد لم يُنفَّذ",
                f"العميل \"{case.customer.name}\" لم يلتزم بوعد السداد المستحق بتاريخ {promise.promised_date.isoformat()}",
                case_id=case.id,
            )
        broken += 1

    db.commit()
    return broken
