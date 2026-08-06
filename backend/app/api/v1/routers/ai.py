import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.application.ai_service import (
    analyze_collector_performance,
    rank_customers_by_priority,
    suggest_best_contact_time,
    suggest_collection_plan,
    summarize_customer,
)
from app.core.deps import get_current_user
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/ai", tags=["ai"], dependencies=[Depends(get_current_user)])


@router.get("/customer/{customer_id}/summary")
async def get_customer_summary(customer_id: uuid.UUID, db: Session = Depends(get_db)):
    return {"summary": await summarize_customer(customer_id, db)}


@router.get("/customer/{customer_id}/collection-plan")
async def get_customer_collection_plan(customer_id: uuid.UUID, db: Session = Depends(get_db)):
    return {"plan": await suggest_collection_plan(customer_id, db)}


@router.get("/customers/priority-ranking")
async def get_priority_ranking(db: Session = Depends(get_db)):
    return await rank_customers_by_priority(db)


@router.get("/customer/{customer_id}/best-contact-time")
async def get_best_contact_time(customer_id: uuid.UUID, db: Session = Depends(get_db)):
    return {"recommendation": await suggest_best_contact_time(customer_id, db)}


@router.get("/collector/{collector_id}/performance-analysis")
async def get_collector_performance_analysis(collector_id: uuid.UUID, db: Session = Depends(get_db)):
    return {"analysis": await analyze_collector_performance(collector_id, db)}
