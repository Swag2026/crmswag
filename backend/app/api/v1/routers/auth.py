from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.application.audit_service import log_event
from app.core.deps import get_current_user
from app.core.rate_limit import check_rate_limit
from app.core.security import create_access_token, create_refresh_token, decode_token, verify_password
from app.infrastructure.db.models import AppUser
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/auth", tags=["auth"])


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class MeResponse(BaseModel):
    email: str
    full_name: str
    roles: list[str]
    permissions: list[str]


@router.post("/login", response_model=TokenResponse)
def login(request: Request, form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    # Two windows: per-IP guards against spraying many accounts from one
    # source; per-email guards a single targeted account even if the
    # attempts are spread across many IPs.
    check_rate_limit(f"login:ip:{client_ip}", max_attempts=20, window_seconds=300)
    check_rate_limit(f"login:email:{form_data.username}", max_attempts=5, window_seconds=300)

    user = db.query(AppUser).filter_by(email=form_data.username).one_or_none()
    if not user or not user.is_active or not verify_password(form_data.password, user.password_hash):
        log_event(db, "login_failed", user_email=form_data.username, ip_address=client_ip)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="البريد الإلكتروني أو كلمة المرور غير صحيحة")

    log_event(db, "login_success", user_id=user.id, user_email=user.email, ip_address=client_ip)
    return TokenResponse(access_token=create_access_token(user.email), refresh_token=create_refresh_token(user.email))


@router.post("/refresh", response_model=TokenResponse)
def refresh(body: RefreshRequest, db: Session = Depends(get_db)):
    payload = decode_token(body.refresh_token)
    if not payload or payload.get("type") != "refresh":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh Token غير صالح")
    user = db.query(AppUser).filter_by(email=payload.get("sub")).one_or_none()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="المستخدم غير موجود أو غير مفعّل")
    return TokenResponse(access_token=create_access_token(user.email), refresh_token=create_refresh_token(user.email))


@router.get("/me", response_model=MeResponse)
def me(user: AppUser = Depends(get_current_user)):
    permissions = sorted({p.code for role in user.roles for p in role.permissions})
    return MeResponse(email=user.email, full_name=user.full_name, roles=[r.code for r in user.roles], permissions=permissions)
