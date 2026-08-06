from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.application.aging_service import aging_summary
from app.core.deps import require_permission
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/aging", tags=["aging"], dependencies=[Depends(require_permission("aging:view"))])


@router.get("/summary")
def get_aging_summary(db: Session = Depends(get_db)):
    return aging_summary(db)
