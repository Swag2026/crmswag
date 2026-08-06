from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.application.notification_service import send_slack, send_sms, send_teams, send_telegram, send_whatsapp
from app.core.deps import require_permission
from app.infrastructure.db.session import get_db

router = APIRouter(
    prefix="/notifications/channels", tags=["notifications"], dependencies=[Depends(require_permission("admin:manage_roles"))]
)

SENDERS = {
    "whatsapp": lambda target, msg: send_whatsapp(target, msg),
    "sms": lambda target, msg: send_sms(target, msg),
    "telegram": lambda target, msg: send_telegram(target, msg),
    "teams": lambda target, msg: send_teams(msg),
    "slack": lambda target, msg: send_slack(msg),
}


class ChannelTestIn(BaseModel):
    channel: str
    target: str


@router.post("/test")
def test_channel(body: ChannelTestIn, db: Session = Depends(get_db)):
    sender = SENDERS.get(body.channel)
    if not sender:
        raise HTTPException(status_code=400, detail="قناة غير مدعومة")
    success = sender(body.target, "رسالة اختبار من نظام CRM")
    message = "تم إرسال رسالة الاختبار بنجاح" if success else "فشل الإرسال — تحقق من الإعدادات أو بيانات الاعتماد"
    return {"success": success, "message": message}
