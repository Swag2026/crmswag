"""Endpoints that replace Celery beat's scheduled jobs in production.
Vercel Cron calls these on a schedule (see /vercel.json) instead of a
persistent Celery worker/beat process, which can't run in a serverless
deployment. Each one just calls the same service function the old Celery
task called — only the trigger mechanism changed.

Guarded by a shared secret rather than a user permission: these aren't
called by a logged-in user, they're called by Vercel's cron dispatcher
(or manually via curl for testing/local dev).
"""

import logging

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.application.collection_service import check_broken_promises
from app.application.risk_service import recompute_all
from app.core.config import get_settings
from app.core.deps import get_current_user
from app.infrastructure.db.models import SyncLog
from app.infrastructure.db.session import get_db, SessionLocal
from app.infrastructure.odoo.sync_service import run_full_sync

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/internal/cron", tags=["cron"])


def _verify_cron_secret(authorization: str | None) -> None:
    settings = get_settings()
    expected = f"Bearer {settings.cron_secret}"
    if not authorization or authorization != expected:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="غير مصرح")


def _with_db(fn) -> dict:
    db: Session = SessionLocal()
    try:
        return {"ok": True, "result": fn(db)}
    finally:
        db.close()


@router.get("/sync")
def cron_sync(authorization: str | None = Header(default=None)):
    _verify_cron_secret(authorization)
    result = _with_db(run_full_sync)
    logger.info("cron Odoo sync finished: %s", result)
    return result


@router.get("/check-promises")
def cron_check_promises(authorization: str | None = Header(default=None)):
    _verify_cron_secret(authorization)
    result = _with_db(check_broken_promises)
    logger.info("cron broken-promise check finished: %s", result)
    return result


@router.get("/compute-risk")
def cron_compute_risk(authorization: str | None = Header(default=None)):
    _verify_cron_secret(authorization)
    result = _with_db(recompute_all)
    logger.info("cron risk score recompute finished: %s", result)
    return result


@router.get("/sync-status")
def sync_status(db: Session = Depends(get_db), user=Depends(get_current_user)):
    """JWT-authed status check for the frontend (unlike the /internal/cron/*
    endpoints above, which are secret-guarded for the scheduler)."""
    latest = db.query(SyncLog).order_by(SyncLog.started_at.desc()).first()
    if not latest:
        return {"last_sync_at": None, "status": "never_run"}
    return {
        "last_sync_at": (latest.finished_at or latest.started_at).isoformat(),
        "status": latest.status,
        "records_synced": latest.records_synced,
    }
