import logging
import smtplib
import uuid
from email.mime.text import MIMEText

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.infrastructure.db.models import AppUser, Notification

logger = logging.getLogger(__name__)


def create_in_app(db: Session, user_id: uuid.UUID, title: str, body: str, case_id: uuid.UUID | None = None) -> Notification:
    from datetime import datetime

    notification = Notification(
        user_id=user_id,
        channel="in_app",
        title=title,
        body=body,
        case_id=case_id,
        status="sent",
        sent_at=datetime.utcnow(),
    )
    db.add(notification)
    db.commit()
    db.refresh(notification)
    return notification


def send_email(db: Session, user_id: uuid.UUID, subject: str, body: str, case_id: uuid.UUID | None = None) -> Notification:
    from datetime import datetime

    settings = get_settings()
    user = db.query(AppUser).filter_by(id=user_id).one()

    notification = Notification(user_id=user_id, channel="email", title=subject, body=body, case_id=case_id, status="pending")
    db.add(notification)
    db.commit()
    db.refresh(notification)

    try:
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = settings.smtp_from
        msg["To"] = user.email

        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
            if settings.smtp_use_tls:
                server.starttls()
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.sendmail(settings.smtp_from, [user.email], msg.as_string())

        notification.status = "sent"
        notification.sent_at = datetime.utcnow()
    except Exception as exc:  # noqa: BLE001
        notification.status = "failed"
        notification.error_message = str(exc)
        logger.warning("email notification failed for user %s: %s", user_id, exc)

    db.add(notification)
    db.commit()
    db.refresh(notification)
    return notification


def list_notifications(db: Session, user_id: uuid.UUID, unread_only: bool, page: int, page_size: int) -> dict:
    query = db.query(Notification).filter(Notification.user_id == user_id, Notification.channel == "in_app")
    if unread_only:
        query = query.filter(Notification.is_read.is_(False))
    total = query.count()
    rows = query.order_by(Notification.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "items": [
            {
                "id": str(n.id),
                "title": n.title,
                "body": n.body,
                "case_id": str(n.case_id) if n.case_id else None,
                "is_read": n.is_read,
                "created_at": n.created_at.isoformat(),
            }
            for n in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def unread_count(db: Session, user_id: uuid.UUID) -> int:
    return (
        db.query(func.count(Notification.id))
        .filter(Notification.user_id == user_id, Notification.channel == "in_app", Notification.is_read.is_(False))
        .scalar()
    )


def mark_read(db: Session, user_id: uuid.UUID, notification_id: uuid.UUID) -> None:
    db.query(Notification).filter_by(id=notification_id, user_id=user_id).update({"is_read": True})
    db.commit()


def mark_all_read(db: Session, user_id: uuid.UUID) -> None:
    db.query(Notification).filter_by(user_id=user_id, is_read=False).update({"is_read": True})
    db.commit()


# ---------------------------------------------------------------------------
# Extra channels (Prompt 3) — each skips gracefully (returns False, logs a
# warning) when its credentials aren't configured, rather than raising.
# ---------------------------------------------------------------------------

import requests  # noqa: E402


def send_whatsapp(phone: str, message: str) -> bool:
    settings = get_settings()
    if not settings.twilio_account_sid:
        logger.warning("send_whatsapp skipped: TWILIO_ACCOUNT_SID not configured")
        return False
    try:
        resp = requests.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{settings.twilio_account_sid}/Messages.json",
            data={"From": settings.twilio_whatsapp_from, "To": f"whatsapp:{phone}", "Body": message},
            auth=(settings.twilio_account_sid, settings.twilio_auth_token),
            timeout=10,
        )
        resp.raise_for_status()
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("send_whatsapp failed: %s", exc)
        return False


def send_sms(phone: str, message: str) -> bool:
    settings = get_settings()
    if not settings.twilio_account_sid:
        logger.warning("send_sms skipped: TWILIO_ACCOUNT_SID not configured")
        return False
    try:
        resp = requests.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{settings.twilio_account_sid}/Messages.json",
            data={"From": settings.twilio_sms_from, "To": phone, "Body": message},
            auth=(settings.twilio_account_sid, settings.twilio_auth_token),
            timeout=10,
        )
        resp.raise_for_status()
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("send_sms failed: %s", exc)
        return False


def send_telegram(chat_id: str, message: str) -> bool:
    settings = get_settings()
    if not settings.telegram_bot_token:
        logger.warning("send_telegram skipped: TELEGRAM_BOT_TOKEN not configured")
        return False
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
            json={"chat_id": chat_id, "text": message, "parse_mode": "HTML"},
            timeout=10,
        )
        resp.raise_for_status()
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("send_telegram failed: %s", exc)
        return False


def send_teams(message: str) -> bool:
    settings = get_settings()
    if not settings.teams_webhook_url:
        logger.warning("send_teams skipped: TEAMS_WEBHOOK_URL not configured")
        return False
    try:
        resp = requests.post(settings.teams_webhook_url, json={"@type": "MessageCard", "text": message}, timeout=10)
        resp.raise_for_status()
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("send_teams failed: %s", exc)
        return False


def send_slack(message: str) -> bool:
    settings = get_settings()
    if not settings.slack_webhook_url:
        logger.warning("send_slack skipped: SLACK_WEBHOOK_URL not configured")
        return False
    try:
        resp = requests.post(settings.slack_webhook_url, json={"text": message}, timeout=10)
        resp.raise_for_status()
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("send_slack failed: %s", exc)
        return False
