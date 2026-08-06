from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List

from app.database import get_db
from app.models import User, UserRole
from app.schemas import DriverCreate, DriverUpdate, DriverOut
from app.auth import require_admin, hash_password

router = APIRouter(prefix="/api/drivers", tags=["drivers"], dependencies=[Depends(require_admin)])


@router.get("", response_model=List[DriverOut])
def list_drivers(db: Session = Depends(get_db)):
    return db.query(User).filter(User.role == UserRole.driver).order_by(User.full_name).all()


@router.post("", response_model=DriverOut)
def create_driver(payload: DriverCreate, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.username == payload.username).first()
    if existing:
        raise HTTPException(status_code=400, detail="Ye username pehle se hai")

    driver = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        phone=payload.phone,
        role=UserRole.driver,
        is_active=True,
    )
    db.add(driver)
    db.commit()
    db.refresh(driver)
    return driver


@router.patch("/{driver_id}", response_model=DriverOut)
def update_driver(driver_id: str, payload: DriverUpdate, db: Session = Depends(get_db)):
    driver = db.query(User).filter(User.id == driver_id, User.role == UserRole.driver).first()
    if not driver:
        raise HTTPException(status_code=404, detail="Driver nahi mila")

    if payload.full_name is not None:
        driver.full_name = payload.full_name
    if payload.phone is not None:
        driver.phone = payload.phone
    if payload.is_active is not None:
        driver.is_active = payload.is_active
    if payload.password:
        driver.password_hash = hash_password(payload.password)

    db.commit()
    db.refresh(driver)
    return driver


@router.delete("/{driver_id}")
def delete_driver(driver_id: str, db: Session = Depends(get_db)):
    driver = db.query(User).filter(User.id == driver_id, User.role == UserRole.driver).first()
    if not driver:
        raise HTTPException(status_code=404, detail="Driver nahi mila")
    driver.is_active = False  # soft delete - keeps order history intact
    db.commit()
    return {"ok": True}
