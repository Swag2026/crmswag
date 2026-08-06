"""AI-assisted collection insights (Prompt 1) — calls the Anthropic API.

Every function degrades gracefully: if ANTHROPIC_API_KEY isn't set, or the
Redis/API call fails, we raise HTTPException(503) rather than crash, and
the frontend shows an Arabic error banner. Results are cached in Redis for
1 hour per (function, id) since these are relatively expensive/slow calls.
"""

import json
import uuid
from datetime import date

import httpx
from fastapi import HTTPException
from sqlalchemy import Date, func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.infrastructure.db.models import Collector, CollectionActivity, CollectionCase, Customer, Invoice, PromiseToPay, RiskScore
from app.infrastructure.redis_client import redis_client

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_MODEL = "claude-sonnet-4-6"
CACHE_TTL_SECONDS = 3600


async def _call_claude(prompt: str, max_tokens: int = 800) -> str:
    settings = get_settings()
    if not settings.anthropic_api_key:
        raise HTTPException(status_code=503, detail="ميزات الذكاء الاصطناعي غير مفعّلة (لم يتم ضبط مفتاح API)")

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                ANTHROPIC_URL,
                headers={
                    "x-api-key": settings.anthropic_api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": ANTHROPIC_MODEL,
                    "max_tokens": max_tokens,
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            resp.raise_for_status()
            data = resp.json()
            text_blocks = [b["text"] for b in data.get("content", []) if b.get("type") == "text"]
            return "\n".join(text_blocks).strip()
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail="تعذّر الاتصال بخدمة الذكاء الاصطناعي") from exc


def _cache_get(key: str) -> str | None:
    try:
        return redis_client.get(key)
    except Exception:  # noqa: BLE001
        return None


def _cache_set(key: str, value: str) -> None:
    try:
        redis_client.set(key, value, ex=CACHE_TTL_SECONDS)
    except Exception:  # noqa: BLE001
        pass


def _customer_financial_snapshot(db: Session, customer_id: uuid.UUID) -> dict | None:
    customer = db.query(Customer).filter_by(id=customer_id).one_or_none()
    if not customer:
        return None

    total_balance = (
        db.query(func.coalesce(func.sum(Invoice.amount_residual), 0))
        .filter(Invoice.customer_id == customer_id, Invoice.amount_residual > 0)
        .scalar()
    )
    total_overdue = (
        db.query(func.coalesce(func.sum(Invoice.amount_residual), 0))
        .filter(Invoice.customer_id == customer_id, Invoice.amount_residual > 0, Invoice.due_date < date.today())
        .scalar()
    )
    active_cases = (
        db.query(func.count(CollectionCase.id))
        .filter(CollectionCase.customer_id == customer_id, CollectionCase.status.notin_(["closed", "paid"]))
        .scalar()
    )
    risk = db.query(RiskScore).filter_by(customer_id=customer_id).one_or_none()
    broken_promises = (
        db.query(func.count(PromiseToPay.id))
        .join(CollectionCase, CollectionCase.id == PromiseToPay.case_id)
        .filter(CollectionCase.customer_id == customer_id, PromiseToPay.status == "broken")
        .scalar()
    )

    return {
        "name": customer.name,
        "total_balance": float(total_balance),
        "total_overdue": float(total_overdue),
        "active_cases": active_cases,
        "risk_band": risk.risk_band if risk else "غير محدد",
        "broken_promises": broken_promises,
    }


async def summarize_customer(customer_id: uuid.UUID, db: Session) -> str:
    cache_key = f"ai:summarize_customer:{customer_id}"
    cached = _cache_get(cache_key)
    if cached:
        return cached

    snapshot = _customer_financial_snapshot(db, customer_id)
    if not snapshot:
        raise HTTPException(status_code=404, detail="العميل غير موجود")

    prompt = (
        "أنت محلل ائتماني. اكتب فقرة احترافية بالعربية (٤-٦ أسطر) تلخص الوضع المالي للعميل التالي:\n"
        f"الاسم: {snapshot['name']}\n"
        f"الرصيد المستحق: {snapshot['total_balance']:.0f} ريال\n"
        f"المتأخر: {snapshot['total_overdue']:.0f} ريال\n"
        f"عدد الحالات النشطة: {snapshot['active_cases']}\n"
        f"فئة المخاطر: {snapshot['risk_band']}\n"
        f"عدد الوعود المكسورة: {snapshot['broken_promises']}\n"
        "اكتب الملخص فقط بدون مقدمات."
    )
    result = await _call_claude(prompt)
    _cache_set(cache_key, result)
    return result


async def suggest_collection_plan(customer_id: uuid.UUID, db: Session) -> str:
    cache_key = f"ai:suggest_collection_plan:{customer_id}"
    cached = _cache_get(cache_key)
    if cached:
        return cached

    snapshot = _customer_financial_snapshot(db, customer_id)
    if not snapshot:
        raise HTTPException(status_code=404, detail="العميل غير موجود")

    activity_counts = dict(
        db.query(CollectionActivity.type, func.count(CollectionActivity.id))
        .join(CollectionCase, CollectionCase.id == CollectionActivity.case_id)
        .filter(CollectionCase.customer_id == customer_id)
        .group_by(CollectionActivity.type)
        .all()
    )

    prompt = (
        "أنت مستشار تحصيل ديون. بناءً على البيانات التالية، اقترح بالعربية: "
        "أفضل وسيلة تواصل، خطة سداد مقترحة، وتوصية للتصعيد (قانوني/شطب/استمرار) مع السبب.\n"
        f"الاسم: {snapshot['name']}\n"
        f"الرصيد المستحق: {snapshot['total_balance']:.0f} ريال\n"
        f"المتأخر: {snapshot['total_overdue']:.0f} ريال\n"
        f"فئة المخاطر: {snapshot['risk_band']}\n"
        f"عدد الوعود المكسورة: {snapshot['broken_promises']}\n"
        f"عدد الأنشطة حسب النوع: {activity_counts}\n"
        "أجب بنقاط واضحة بالعربية فقط."
    )
    result = await _call_claude(prompt)
    _cache_set(cache_key, result)
    return result


async def rank_customers_by_priority(db: Session) -> list[dict]:
    cache_key = "ai:rank_customers_by_priority:all"
    cached = _cache_get(cache_key)
    if cached:
        try:
            return json.loads(cached)
        except json.JSONDecodeError:
            pass

    today = date.today()
    days_overdue_expr = func.max(func.coalesce(func.current_date() - Invoice.due_date, 0))
    rows = (
        db.query(Customer, func.sum(Invoice.amount_residual).label("overdue"), days_overdue_expr.label("days_overdue"))
        .join(Invoice, Invoice.customer_id == Customer.id)
        .filter(Invoice.amount_residual > 0, Invoice.due_date < today)
        .group_by(Customer.id)
        .order_by(func.sum(Invoice.amount_residual).desc())
        .limit(20)
        .all()
    )

    risk_map = {r.customer_id: (r.risk_score, r.risk_band) for r in db.query(RiskScore).all()}
    promise_counts = dict(
        db.query(CollectionCase.customer_id, func.count(PromiseToPay.id))
        .join(PromiseToPay, PromiseToPay.case_id == CollectionCase.id)
        .filter(PromiseToPay.status == "broken")
        .group_by(CollectionCase.customer_id)
        .all()
    )

    customers_data = []
    for c, overdue, days_overdue in rows:
        risk_score, risk_band = risk_map.get(c.id, (None, "غير محدد"))
        customers_data.append(
            {
                "customer_id": str(c.id),
                "name": c.name,
                "overdue_amount": float(overdue or 0),
                "risk_score": float(risk_score) if risk_score is not None else None,
                "days_overdue": int(days_overdue or 0),
                "broken_promises": promise_counts.get(c.id, 0),
            }
        )

    if not customers_data:
        return []

    prompt = (
        "أنت مدير تحصيل ديون. رتّب العملاء التالين حسب أولوية التحصيل (الأكثر إلحاحاً أولاً). "
        "أعد النتيجة بصيغة JSON فقط (بدون أي نص إضافي) على شكل قائمة عناصر: "
        '{"rank": <رقم>, "customer_id": "<المعرف>", "name": "<الاسم>", "reason": "<سبب قصير بالعربية>"}.\n\n'
        f"بيانات العملاء: {json.dumps(customers_data, ensure_ascii=False)}"
    )
    raw = await _call_claude(prompt, max_tokens=2000)
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
    try:
        ranked = json.loads(cleaned)
    except json.JSONDecodeError:
        # Fall back to the pre-sorted list (already ordered by overdue amount) if the
        # model didn't return clean JSON, so the endpoint still returns something useful.
        ranked = [
            {"rank": i + 1, "customer_id": d["customer_id"], "name": d["name"], "reason": "مرتب حسب حجم المتأخرات"}
            for i, d in enumerate(customers_data)
        ]

    _cache_set(cache_key, json.dumps(ranked, ensure_ascii=False))
    return ranked


async def suggest_best_contact_time(customer_id: uuid.UUID, db: Session) -> str:
    cache_key = f"ai:suggest_best_contact_time:{customer_id}"
    cached = _cache_get(cache_key)
    if cached:
        return cached

    activities = (
        db.query(CollectionActivity)
        .join(CollectionCase, CollectionCase.id == CollectionActivity.case_id)
        .filter(CollectionCase.customer_id == customer_id, CollectionActivity.completed_at.isnot(None))
        .all()
    )
    if not activities:
        raise HTTPException(status_code=404, detail="لا توجد بيانات تواصل كافية لهذا العميل")

    positive_words = ["وعد", "دفع", "موافق", "تم السداد", "إيجاب"]
    pattern = []
    for a in activities:
        outcome = a.outcome or ""
        is_positive = any(w in outcome for w in positive_words)
        pattern.append(
            {
                "day": a.completed_at.strftime("%A") if a.completed_at else None,
                "hour": a.completed_at.hour if a.completed_at else None,
                "positive": is_positive,
            }
        )

    prompt = (
        "بناءً على أنماط التواصل التالية مع العميل (يوم، ساعة، هل كانت النتيجة إيجابية)، "
        "اقترح بالعربية أفضل يوم ووقت للاتصال بهذا العميل مع سبب مختصر.\n"
        f"البيانات: {json.dumps(pattern, ensure_ascii=False)}\n"
        "أجب بجملتين فقط بالعربية."
    )
    result = await _call_claude(prompt, max_tokens=300)
    _cache_set(cache_key, result)
    return result


async def analyze_collector_performance(collector_id: uuid.UUID, db: Session) -> str:
    cache_key = f"ai:analyze_collector_performance:{collector_id}"
    cached = _cache_get(cache_key)
    if cached:
        return cached

    collector = db.query(Collector).filter_by(id=collector_id).one_or_none()
    if not collector:
        raise HTTPException(status_code=404, detail="المحصل غير موجود")

    total_cases = db.query(func.count(CollectionCase.id)).filter(CollectionCase.collector_id == collector_id).scalar() or 0
    closed_cases = (
        db.query(func.count(CollectionCase.id))
        .filter(CollectionCase.collector_id == collector_id, CollectionCase.status == "closed")
        .scalar()
        or 0
    )
    paid_cases = (
        db.query(func.count(CollectionCase.id))
        .filter(CollectionCase.collector_id == collector_id, CollectionCase.status == "paid")
        .scalar()
        or 0
    )
    collection_rate = (paid_cases / total_cases * 100) if total_cases else 0.0

    broken_promises = (
        db.query(func.count(PromiseToPay.id))
        .join(CollectionCase, CollectionCase.id == PromiseToPay.case_id)
        .filter(CollectionCase.collector_id == collector_id, PromiseToPay.status == "broken")
        .scalar()
        or 0
    )
    activity_counts = dict(
        db.query(CollectionActivity.type, func.count(CollectionActivity.id))
        .join(CollectionCase, CollectionCase.id == CollectionActivity.case_id)
        .filter(CollectionCase.collector_id == collector_id)
        .group_by(CollectionActivity.type)
        .all()
    )
    avg_age_days = (
        db.query(func.avg(func.coalesce(func.current_date() - func.cast(CollectionCase.opened_at, Date), 0)))
        .filter(CollectionCase.collector_id == collector_id)
        .scalar()
    )

    prompt = (
        "أنت مدير فريق تحصيل. اكتب تحليل أداء بالعربية (نقاط قوة ونقاط ضعف) للمحصل التالي:\n"
        f"إجمالي الحالات: {total_cases}\n"
        f"الحالات المغلقة: {closed_cases}\n"
        f"نسبة التحصيل: {collection_rate:.0f}%\n"
        f"متوسط عمر الحالة بالأيام: {round(float(avg_age_days or 0), 1)}\n"
        f"عدد الوعود المكسورة في حالاته: {broken_promises}\n"
        f"عدد الأنشطة حسب النوع: {activity_counts}\n"
        "أجب بفقرتين قصيرتين بالعربية: نقاط القوة، ثم نقاط تحتاج تحسين."
    )
    result = await _call_claude(prompt)
    _cache_set(cache_key, result)
    return result
