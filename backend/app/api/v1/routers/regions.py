from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.application.region_service import get_region_analysis, get_region_customers
from app.core.deps import get_current_user
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/regions", tags=["regions"], dependencies=[Depends(get_current_user)])


@router.get("/analysis")
def region_analysis(db: Session = Depends(get_db)):
    return get_region_analysis(db)


@router.get("/customers")
def region_customers(region: str, db: Session = Depends(get_db)):
    return get_region_customers(db, region)
