"""Saudi region derivation and region-level debt analysis (Prompt 4).

Customer.region is an optional stored override (added by migration
a1b2c3d4e5f6); when it isn't set we derive a region from Customer.city
via SAUDI_CITY_TO_REGION. Unknown cities fall back to the city name
itself so nothing silently disappears from the analysis.
"""

from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.infrastructure.db.models import Customer, Invoice

SAUDI_CITY_TO_REGION: dict[str, str] = {
    "الرياض": "منطقة الرياض",
    "رياض": "منطقة الرياض",
    "جدة": "منطقة مكة المكرمة",
    "مكة": "منطقة مكة المكرمة",
    "الطائف": "منطقة مكة المكرمة",
    "المدينة المنورة": "منطقة المدينة المنورة",
    "ينبع": "منطقة المدينة المنورة",
    "الدمام": "المنطقة الشرقية",
    "الخبر": "المنطقة الشرقية",
    "الجبيل": "المنطقة الشرقية",
    "الأحساء": "المنطقة الشرقية",
    "أبها": "منطقة عسير",
    "خميس مشيط": "منطقة عسير",
    "تبوك": "منطقة تبوك",
    "القصيم": "منطقة القصيم",
    "بريدة": "منطقة القصيم",
    "حائل": "منطقة حائل",
    "جازان": "منطقة جازان",
    "نجران": "منطقة نجران",
    "الباحة": "منطقة الباحة",
    "عرعر": "منطقة الحدود الشمالية",
    "سكاكا": "منطقة الجوف",
}


def get_region_from_city(city: str | None) -> str:
    if not city:
        return "غير محدد"
    for key, region in SAUDI_CITY_TO_REGION.items():
        if key.strip() == city.strip():
            return region
    return city


def get_region_analysis(db: Session) -> list[dict]:
    customers = db.query(Customer).all()
    balances = dict(
        db.query(Invoice.customer_id, func.sum(Invoice.amount_residual))
        .filter(Invoice.amount_residual > 0)
        .group_by(Invoice.customer_id)
        .all()
    )
    overdues = dict(
        db.query(Invoice.customer_id, func.sum(Invoice.amount_residual))
        .filter(Invoice.amount_residual > 0, Invoice.due_date < date.today())
        .group_by(Invoice.customer_id)
        .all()
    )

    regions: dict[str, dict] = {}
    for c in customers:
        region = c.region or get_region_from_city(c.city)
        balance = float(balances.get(c.id, 0) or 0)
        overdue = float(overdues.get(c.id, 0) or 0)
        if balance <= 0:
            continue
        entry = regions.setdefault(region, {"region": region, "customer_count": 0, "total_debt": 0.0, "overdue_amount": 0.0})
        entry["customer_count"] += 1
        entry["total_debt"] += balance
        entry["overdue_amount"] += overdue

    result = []
    for entry in regions.values():
        entry["total_debt"] = round(entry["total_debt"], 2)
        entry["overdue_amount"] = round(entry["overdue_amount"], 2)
        entry["collection_rate"] = round((1 - entry["overdue_amount"] / entry["total_debt"]) * 100, 1) if entry["total_debt"] else 0.0
        result.append(entry)

    return sorted(result, key=lambda r: r["total_debt"], reverse=True)


def get_region_customers(db: Session, region: str) -> list[dict]:
    balance_subq = (
        db.query(Invoice.customer_id, func.sum(Invoice.amount_residual).label("balance"))
        .filter(Invoice.amount_residual > 0)
        .group_by(Invoice.customer_id)
        .subquery()
    )
    overdue_subq = (
        db.query(Invoice.customer_id, func.sum(Invoice.amount_residual).label("overdue"))
        .filter(Invoice.amount_residual > 0, Invoice.due_date < date.today())
        .group_by(Invoice.customer_id)
        .subquery()
    )

    rows = (
        db.query(Customer, balance_subq.c.balance, overdue_subq.c.overdue)
        .outerjoin(balance_subq, balance_subq.c.customer_id == Customer.id)
        .outerjoin(overdue_subq, overdue_subq.c.customer_id == Customer.id)
        .all()
    )

    items = []
    for c, balance, overdue in rows:
        c_region = c.region or get_region_from_city(c.city)
        if c_region != region:
            continue
        items.append(
            {
                "customer_id": str(c.id),
                "name": c.name,
                "total_debt": float(balance or 0),
                "overdue_amount": float(overdue or 0),
            }
        )
    return sorted(items, key=lambda r: r["total_debt"], reverse=True)
