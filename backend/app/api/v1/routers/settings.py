import json
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.application.risk_service import recompute_all
from app.core.deps import get_current_user, require_permission
from app.infrastructure.db.models import AppUser, Collector, CollectionCase, Customer, Invoice, Payment
from app.infrastructure.db.session import get_db
from app.infrastructure.odoo.sync_service import run_full_sync
from app.infrastructure.redis_client import redis_client

router = APIRouter(prefix="/settings", tags=["settings"], dependencies=[Depends(get_current_user)])

DEFAULT_RISK_WEIGHTS = {"overdue_ratio": 35, "aging_severity": 30, "broken_promises": 20, "case_count": 15}
RISK_WEIGHTS_REDIS_KEY = "settings:risk_weights"


@router.get("/system-info")
def system_info(db: Session = Depends(get_db)):
    db_size_mb = db.execute(text("SELECT pg_database_size(current_database()) / 1048576.0")).scalar()
    return {
        "version": "1.0.0",
        "db_size_mb": round(float(db_size_mb or 0), 2),
        "customer_count": db.query(func.count(Customer.id)).scalar() or 0,
        "invoice_count": db.query(func.count(Invoice.id)).scalar() or 0,
        "payment_count": db.query(func.count(Payment.id)).scalar() or 0,
        "case_count": db.query(func.count(CollectionCase.id)).scalar() or 0,
        "user_count": db.query(func.count(AppUser.id)).scalar() or 0,
        "active_collectors": db.query(func.count(Collector.id)).scalar() or 0,
    }


@router.get("/collector-targets")
def get_collector_targets(db: Session = Depends(get_db)):
    rows = db.query(Collector, AppUser.full_name).join(AppUser, AppUser.id == Collector.app_user_id).all()
    return [
        {"collector_id": str(c.id), "collector_name": name, "monthly_target": float(c.monthly_target or 0)}
        for c, name in rows
    ]


class CollectorTargetIn(BaseModel):
    collector_id: uuid.UUID
    monthly_target: float


@router.post("/collector-targets")
def set_collector_targets(
    body: list[CollectorTargetIn], db: Session = Depends(get_db), user: AppUser = Depends(require_permission("admin:manage_roles"))
):
    for item in body:
        db.query(Collector).filter_by(id=item.collector_id).update({"monthly_target": item.monthly_target})
    db.commit()
    return get_collector_targets(db)


@router.get("/risk-weights")
def get_risk_weights():
    try:
        stored = redis_client.get(RISK_WEIGHTS_REDIS_KEY)
        if stored:
            return json.loads(stored)
    except Exception:  # noqa: BLE001
        pass
    return DEFAULT_RISK_WEIGHTS


class RiskWeightsIn(BaseModel):
    overdue_ratio: int
    aging_severity: int
    broken_promises: int
    case_count: int


@router.post("/risk-weights")
def set_risk_weights(body: RiskWeightsIn, user: AppUser = Depends(require_permission("admin:manage_roles"))):
    total = body.overdue_ratio + body.aging_severity + body.broken_promises + body.case_count
    if total != 100:
        return {"success": False, "message": "مجموع الأوزان يجب أن يساوي 100"}
    for value in (body.overdue_ratio, body.aging_severity, body.broken_promises, body.case_count):
        if value < 0 or value > 100:
            return {"success": False, "message": "كل وزن يجب أن يكون بين 0 و 100"}
    try:
        redis_client.set(RISK_WEIGHTS_REDIS_KEY, json.dumps(body.model_dump()))
    except Exception:  # noqa: BLE001
        return {"success": False, "message": "تعذر حفظ الإعدادات"}
    return {"success": True, "message": "تم حفظ الأوزان بنجاح"}


@router.post("/sync-now")
def sync_now(db: Session = Depends(get_db), user: AppUser = Depends(require_permission("admin:manage_roles"))):
    try:
        result = run_full_sync(db)
        return {"success": True, "message": "تمت المزامنة بنجاح", "result": result}
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "message": f"فشلت المزامنة: {exc}"}
