from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.application.audit_service import log_event
from app.application.reports_service import (
    AGING_DETAIL_COLUMNS,
    COLLECTION_CASES_COLUMNS,
    aging_detail_rows,
    collection_cases_rows,
    create_report_schedule,
    generate_powerbi_export,
    list_report_schedules,
)
from app.core.deps import require_permission
from app.infrastructure.db.models import AppUser
from app.infrastructure.db.session import get_db
from app.infrastructure.reports.exporter import to_csv, to_pdf, to_xlsx

router = APIRouter(prefix="/reports", tags=["reports"], dependencies=[Depends(require_permission("reports:export"))])

MEDIA_TYPES = {
    "csv": "text/csv",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}


def _export(db: Session, user: AppUser, report_type: str, rows: list[dict], columns, title: str, filename: str, fmt: str) -> Response:
    if fmt == "csv":
        content = to_csv(rows, columns)
    elif fmt == "xlsx":
        content = to_xlsx(rows, columns, title)
    elif fmt == "pdf":
        content = to_pdf(rows, columns, title)
    else:
        raise HTTPException(status_code=400, detail="صيغة غير مدعومة: استخدم csv أو xlsx أو pdf")
    log_event(
        db,
        "report_exported",
        user_id=user.id,
        user_email=user.email,
        entity_type="report",
        entity_id=report_type,
        details={"format": fmt, "row_count": len(rows)},
    )
    return Response(
        content=content,
        media_type=MEDIA_TYPES[fmt],
        headers={"Content-Disposition": f'attachment; filename="{filename}.{fmt}"'},
    )


@router.get("/aging")
def report_aging(
    fmt: str = Query("xlsx", alias="format"), db: Session = Depends(get_db), user: AppUser = Depends(require_permission("reports:export"))
):
    rows = aging_detail_rows(db)
    return _export(db, user, "aging", rows, AGING_DETAIL_COLUMNS, "تقرير أعمار الديون", "aging-report", fmt)


@router.get("/collection-cases")
def report_collection_cases(
    fmt: str = Query("xlsx", alias="format"),
    status: str | None = None,
    db: Session = Depends(get_db),
    user: AppUser = Depends(require_permission("reports:export")),
):
    rows = collection_cases_rows(db, status)
    return _export(db, user, "collection-cases", rows, COLLECTION_CASES_COLUMNS, "تقرير حالات التحصيل", "collection-cases-report", fmt)


@router.get("/powerbi-export")
def report_powerbi_export(db: Session = Depends(get_db), user: AppUser = Depends(require_permission("reports:export"))):
    content = generate_powerbi_export(db)
    log_event(db, "report_exported", user_id=user.id, user_email=user.email, entity_type="report", entity_id="powerbi", details={"format": "zip"})
    return Response(
        content=content,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="crm_powerbi_export.zip"'},
    )


class ReportScheduleIn(BaseModel):
    report_type: str
    frequency: str
    recipients: str
    format: str


@router.post("/schedule")
def create_schedule(body: ReportScheduleIn, db: Session = Depends(get_db), user: AppUser = Depends(require_permission("reports:export"))):
    schedule = create_report_schedule(db, body.report_type, body.frequency, body.recipients, body.format, user.id)
    return {
        "id": str(schedule.id),
        "report_type": schedule.report_type,
        "frequency": schedule.frequency,
        "recipients": schedule.recipients,
        "format": schedule.format,
        "is_active": schedule.is_active,
        "created_at": schedule.created_at.isoformat(),
    }


@router.get("/schedules")
def get_schedules(db: Session = Depends(get_db)):
    return list_report_schedules(db)
