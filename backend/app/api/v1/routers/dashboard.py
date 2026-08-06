from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.application.dashboard_service import (
    aging_donut_widget,
    collection_forecast_widget,
    collection_rate_widget,
    collection_trend,
    customer_health_widget,
    daily_collection_widget,
    dashboard_summary,
    outstanding_trend_widget,
    region_summary_widget,
    top_collectors_widget,
    top_debtors,
)
from app.core.deps import require_permission
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/dashboard", tags=["dashboard"], dependencies=[Depends(require_permission("dashboard:view"))])


@router.get("/summary")
def get_summary(db: Session = Depends(get_db)):
    return dashboard_summary(db)


@router.get("/collection-trend")
def get_collection_trend(days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db)):
    return collection_trend(db, days)


@router.get("/top-debtors")
def get_top_debtors(limit: int = Query(10, ge=1, le=50), db: Session = Depends(get_db)):
    return top_debtors(db, limit)


@router.get("/collection-rate")
def get_collection_rate(db: Session = Depends(get_db)):
    return collection_rate_widget(db)


@router.get("/customer-health")
def get_customer_health(db: Session = Depends(get_db)):
    return customer_health_widget(db)


@router.get("/top-collectors")
def get_top_collectors(db: Session = Depends(get_db)):
    return top_collectors_widget(db)


@router.get("/region-summary")
def get_region_summary(db: Session = Depends(get_db)):
    return region_summary_widget(db)


@router.get("/outstanding-trend")
def get_outstanding_trend(db: Session = Depends(get_db)):
    return outstanding_trend_widget(db)


@router.get("/daily-collection")
def get_daily_collection(db: Session = Depends(get_db)):
    return daily_collection_widget(db)


@router.get("/collection-forecast")
def get_collection_forecast(db: Session = Depends(get_db)):
    return collection_forecast_widget(db)


@router.get("/aging-donut")
def get_aging_donut(db: Session = Depends(get_db)):
    return aging_donut_widget(db)
