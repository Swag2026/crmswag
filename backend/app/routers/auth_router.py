from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas import LoginRequest, Token
from app.auth import verify_password, create_access_token

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=Token)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == payload.username).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Galat username ya password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account deactivated hai, admin se baat karo")

    token = create_access_token({"sub": user.id, "role": user.role.value})
    return Token(
        access_token=token,
        role=user.role,
        full_name=user.full_name,
        user_id=user.id,
    )
