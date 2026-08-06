from datetime import datetime, date
from typing import Optional, List
from pydantic import BaseModel

from app.models import UserRole, OrderStatus


# ---------- Auth ----------
class LoginRequest(BaseModel):
    username: str
    password: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: UserRole
    full_name: str
    user_id: str


# ---------- Users / Drivers ----------
class DriverCreate(BaseModel):
    username: str
    password: str
    full_name: str
    phone: Optional[str] = None


class DriverUpdate(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    is_active: Optional[bool] = None
    password: Optional[str] = None


class DriverOut(BaseModel):
    id: str
    username: str
    full_name: str
    phone: Optional[str]
    is_active: bool

    class Config:
        from_attributes = True


# ---------- Orders ----------
class OrderOut(BaseModel):
    id: str
    odoo_order_id: int
    order_number: str
    customer_name: str
    customer_phone: Optional[str]
    delivery_address: Optional[str]
    delivery_code: Optional[str]
    salesperson: Optional[str]
    odoo_status: Optional[str]
    order_date: Optional[datetime]
    cartons_qty: Optional[float]
    pull_date: date
    sequence: int
    driver_id: Optional[str]
    driver_name: Optional[str] = None
    status: OrderStatus
    notes: Optional[str]

    class Config:
        from_attributes = True


class ReorderItem(BaseModel):
    id: str
    sequence: int


class ReorderRequest(BaseModel):
    items: List[ReorderItem]


class AssignDriverRequest(BaseModel):
    driver_id: Optional[str] = None  # null = unassign


class UpdateStatusRequest(BaseModel):
    status: OrderStatus


class UpdateNotesRequest(BaseModel):
    notes: str


class PullOrdersResponse(BaseModel):
    pulled: int
    updated: int
    total_for_date: int
