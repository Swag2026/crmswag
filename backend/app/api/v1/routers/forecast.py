import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.application.forecast_service import forecast_customer_payment, forecast_default_risk, forecast_monthly_collections
from app.core.deps import get_current_user
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/forecast", tags=["forecast"], dependencies=[Depends(get_current_user)])


@router.get("/monthly")
def get_monthly_forecast(db: Session = Depends(get_db)):
    return forecast_monthly_collections(db)


@router.get("/customer/{customer_id}")
def get_customer_forecast(customer_id: uuid.UUID, db: Session = Depends(get_db)):
    return forecast_customer_payment(db, customer_id)


@router.get("/default-risk")
def get_default_risk_forecast(db: Session = Depends(get_db)):
    return forecast_default_risk(db)
