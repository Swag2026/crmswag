import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.application.region_service import SAUDI_CITY_TO_REGION
from app.application.search_service import (
    create_saved_search,
    delete_saved_search,
    list_saved_searches,
    search_customers,
)
from app.core.deps import get_current_user, require_permission
from app.infrastructure.db.models import AppUser, Customer
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/search", tags=["search"], dependencies=[Depends(require_permission("customers:view"))])


@router.get("")
def search(
    q: str | None = None,
    city: str | None = None,
    branch: str | None = None,
    collector_id: uuid.UUID | None = None,
    status: str | None = None,
    balance_min: float | None = None,
    balance_max: float | None = None,
    region: str | None = None,
    activity_type: str | None = None,
    segment: str | None = None,
    national_id: str | None = None,
    last_payment_from: str | None = None,
    last_payment_to: str | None = None,
    due_date_from: str | None = None,
    due_date_to: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return search_customers(
        db,
        q,
        city,
        branch,
        collector_id,
        status,
        balance_min,
        balance_max,
        page,
        page_size,
        region=region,
        segment=segment,
        national_id=national_id,
        last_payment_from=last_payment_from,
        last_payment_to=last_payment_to,
        due_date_from=due_date_from,
        due_date_to=due_date_to,
    )


@router.get("/filters")
def search_filters(db: Session = Depends(get_db)):
    cities = [r[0] for r in db.query(Customer.city).filter(Customer.city.isnot(None)).distinct().order_by(Customer.city).all()]
    branches = [r[0] for r in db.query(Customer.branch).filter(Customer.branch.isnot(None)).distinct().order_by(Customer.branch).all()]
    segments = [r[0] for r in db.query(Customer.segment).filter(Customer.segment.isnot(None)).distinct().order_by(Customer.segment).all()]
    regions = sorted(set(SAUDI_CITY_TO_REGION.values()))
    return {"cities": cities, "branches": branches, "segments": segments, "regions": regions}


class SavedSearchIn(BaseModel):
    name: str
    filters: dict


@router.post("/saved")
def save_search(body: SavedSearchIn, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    saved = create_saved_search(db, user.id, body.name, body.filters)
    return {"id": str(saved.id), "name": saved.name, "filters": saved.filters, "created_at": saved.created_at.isoformat()}


@router.get("/saved")
def get_saved_searches(db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    return list_saved_searches(db, user.id)


@router.delete("/saved/{saved_search_id}")
def remove_saved_search(saved_search_id: uuid.UUID, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    ok = delete_saved_search(db, user.id, saved_search_id)
    if not ok:
        raise HTTPException(status_code=404, detail="البحث المحفوظ غير موجود")
    return {"success": True}
