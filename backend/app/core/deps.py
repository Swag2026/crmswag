from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.application.audit_service import log_event
from app.core.security import decode_token
from app.infrastructure.db.models import AppUser
from app.infrastructure.db.session import get_db

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> AppUser:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="بيانات الدخول غير صالحة أو منتهية",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        raise credentials_error
    user = db.query(AppUser).filter_by(email=payload.get("sub")).one_or_none()
    if not user or not user.is_active:
        raise credentials_error
    return user


def require_permission(code: str):
    def _checker(user: AppUser = Depends(get_current_user), db: Session = Depends(get_db)) -> AppUser:
        user_permission_codes = {p.code for role in user.roles for p in role.permissions}
        if code not in user_permission_codes:
            log_event(db, "permission_denied", user_id=user.id, user_email=user.email, details={"required_permission": code})
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="ليست لديك صلاحية الوصول لهذا المورد")
        return user

    return _checker
