"""Small CLI for local operations: run a full Odoo sync, or seed RBAC + admin user.

Usage:
    python manage.py sync
    python manage.py seed
    python manage.py seed_cases
    python manage.py check_promises
    python manage.py compute_risk
"""

import sys

from app.infrastructure.db.session import SessionLocal


def cmd_sync() -> None:
    from app.infrastructure.odoo.sync_service import run_full_sync

    db = SessionLocal()
    try:
        result = run_full_sync(db)
        print(result)
    finally:
        db.close()


def cmd_seed() -> None:
    from app.infrastructure.db.models import AppUser, Permission, Role
    from app.core.security import hash_password

    db = SessionLocal()
    try:
        permissions_catalog = [
            ("dashboard:view", "View dashboard KPIs"),
            ("customers:view", "View customer list"),
            ("customers:view_financial", "View customer financial details"),
            ("aging:view", "View aging analysis"),
            ("reports:export", "Export reports"),
            ("admin:manage_roles", "Manage roles and permissions"),
            ("audit:view", "View audit log"),
        ]
        perms = {}
        for code, desc in permissions_catalog:
            perm = db.query(Permission).filter_by(code=code).one_or_none()
            if not perm:
                perm = Permission(code=code, description=desc)
                db.add(perm)
                db.flush()
            perms[code] = perm

        roles_catalog = {
            "admin": ("Admin", list(perms.keys())),
            "finance_manager": ("Finance Manager", ["dashboard:view", "customers:view", "customers:view_financial", "aging:view", "reports:export"]),
            "collection_manager": ("Collection Manager", ["dashboard:view", "customers:view", "customers:view_financial", "aging:view", "reports:export"]),
            "collector": ("Collector", ["dashboard:view", "customers:view", "customers:view_financial"]),
            "sales": ("Sales", ["customers:view"]),
            "auditor": ("Auditor", ["dashboard:view", "customers:view", "aging:view", "reports:export", "audit:view"]),
            "ceo": ("CEO", ["dashboard:view", "customers:view", "aging:view", "reports:export"]),
        }
        role_objs = {}
        for code, (name, perm_codes) in roles_catalog.items():
            role = db.query(Role).filter_by(code=code).one_or_none()
            if not role:
                role = Role(code=code, name=name)
                db.add(role)
                db.flush()
            role.permissions = [perms[c] for c in perm_codes]
            role_objs[code] = role
        db.commit()

        admin_email = "admin@swag.com.sa"
        admin = db.query(AppUser).filter_by(email=admin_email).one_or_none()
        if not admin:
            admin = AppUser(
                email=admin_email,
                full_name="System Admin",
                password_hash=hash_password("ChangeMe123!"),
            )
            db.add(admin)
            db.flush()
        admin.roles = [role_objs["admin"]]
        db.commit()
        print(f"Seeded {len(roles_catalog)} roles, {len(perms)} permissions, admin user: {admin_email} / ChangeMe123!")
    finally:
        db.close()


def cmd_seed_cases() -> None:
    """Creates demo collectors and opens a collection case for every customer
    with an overdue balance. A sample of the largest cases is then assigned
    and walked through a few real workflow steps so the collection
    workspace has meaningful data to demo. This is clearly seed/demo data,
    not fabricated history: every action goes through the same
    collection_service functions the API uses, with real "now" timestamps.
    """
    from datetime import date

    from sqlalchemy import func

    from app.application import collection_service
    from app.core.security import hash_password
    from app.infrastructure.db.models import AppUser, Collector, CollectionCase, Customer, Invoice, Role

    db = SessionLocal()
    try:
        collector_role = db.query(Role).filter_by(code="collector").one()
        demo_collectors = [
            ("khaled.mutairi@swag.com.sa", "خالد المطيري", "الرياض", 300000),
            ("sara.otaibi@swag.com.sa", "سارة العتيبي", "جدة", 250000),
            ("fahad.dosari@swag.com.sa", "فهد الدوسري", "الدمام", 250000),
        ]
        collectors = []
        for email, name, branch, target in demo_collectors:
            user = db.query(AppUser).filter_by(email=email).one_or_none()
            if not user:
                user = AppUser(email=email, full_name=name, password_hash=hash_password("Collector123!"))
                db.add(user)
                db.flush()
            user.roles = [collector_role]
            collector = db.query(Collector).filter_by(app_user_id=user.id).one_or_none()
            if not collector:
                collector = Collector(app_user_id=user.id, branch=branch, monthly_target=target)
                db.add(collector)
                db.flush()
            collectors.append(collector)
        db.commit()

        overdue_rows = (
            db.query(Customer.id, func.sum(Invoice.amount_residual).label("balance"))
            .join(Invoice, Invoice.customer_id == Customer.id)
            .filter(Invoice.amount_residual > 0, Invoice.due_date < date.today())
            .group_by(Customer.id)
            .order_by(func.sum(Invoice.amount_residual).desc())
            .all()
        )

        existing_customer_ids = {c.customer_id for c in db.query(CollectionCase.customer_id).filter(CollectionCase.status != "closed")}

        created = 0
        new_cases = []
        for customer_id, balance in overdue_rows:
            if customer_id in existing_customer_ids:
                continue
            balance = float(balance)
            priority = "high" if balance > 100_000 else "medium" if balance > 20_000 else "low"
            case = CollectionCase(customer_id=customer_id, status="new", priority=priority, balance_snapshot=balance)
            db.add(case)
            new_cases.append(case)
            created += 1
        db.commit()
        for case in new_cases:
            db.refresh(case)

        # Advance the 30 largest still-"new" cases through real workflow steps as a demo.
        # Queried fresh (not just this run's new_cases) so this step is resumable after a partial failure.
        sample = (
            db.query(CollectionCase)
            .filter(CollectionCase.status == "new")
            .order_by(CollectionCase.balance_snapshot.desc())
            .limit(30)
            .all()
        )
        advanced = 0
        for i, case in enumerate(sample):
            collector = collectors[i % len(collectors)]
            actor = collector.app_user
            collection_service.assign_collector(db, case.id, collector.id, actor)
            collection_service.log_activity(db, case.id, "call", notes="تم التواصل مع العميل بخصوص الرصيد المستحق", outcome="تم الرد", actor=actor)
            collection_service.transition_status(db, case.id, "contacted", reason="أول تواصل", actor=actor)
            if i % 3 == 0:
                collection_service.transition_status(db, case.id, "reminder_sent", reason="إرسال تذكير رسمي", actor=actor)
            if i % 5 == 0:
                collection_service.record_promise(db, case.id, round(float(case.balance_snapshot) * 0.5, 2), date.today(), actor=actor)
            advanced += 1

        print(f"Seeded {len(collectors)} collectors, opened {created} new collection cases, advanced {advanced} sample cases through the workflow.")
    finally:
        db.close()


def cmd_check_promises() -> None:
    from app.application.collection_service import check_broken_promises

    db = SessionLocal()
    try:
        count = check_broken_promises(db)
        print(f"{count} promise(s) marked broken")
    finally:
        db.close()


def cmd_compute_risk() -> None:
    from app.application.risk_service import recompute_all

    db = SessionLocal()
    try:
        count = recompute_all(db)
        print(f"risk scores computed for {count} customer(s)")
    finally:
        db.close()


if __name__ == "__main__":
    commands = {
        "sync": cmd_sync,
        "seed": cmd_seed,
        "seed_cases": cmd_seed_cases,
        "check_promises": cmd_check_promises,
        "compute_risk": cmd_compute_risk,
    }
    if len(sys.argv) < 2 or sys.argv[1] not in commands:
        print(__doc__)
        sys.exit(1)
    commands[sys.argv[1]]()
