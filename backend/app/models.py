import enum
import uuid
from datetime import datetime, date as date_type

from sqlalchemy import (
    Column, String, Integer, Float, Boolean, DateTime, Date, ForeignKey, Enum, Text
)
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID

from app.database import Base


def gen_uuid():
    return str(uuid.uuid4())


class UserRole(str, enum.Enum):
    admin = "admin"
    warehouse = "warehouse"
    driver = "driver"


class User(Base):
    """Admin / Warehouse / Driver login accounts."""
    __tablename__ = "users"

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    username = Column(String, unique=True, nullable=False, index=True)
    password_hash = Column(String, nullable=False)
    full_name = Column(String, nullable=False)
    phone = Column(String, nullable=True)
    role = Column(Enum(UserRole), nullable=False, default=UserRole.driver)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Only relevant when role == driver
    orders = relationship("Order", back_populates="driver")


class OrderStatus(str, enum.Enum):
    pending = "pending"          # pulled from odoo, not yet assigned
    assigned = "assigned"        # driver assigned
    out_for_delivery = "out_for_delivery"
    delivered = "delivered"
    cancelled = "cancelled"


class Order(Base):
    """A delivery order pulled from Odoo + local dispatch state."""
    __tablename__ = "orders"

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)

    # --- Odoo source data (read-only, refreshed on pull) ---
    odoo_order_id = Column(Integer, nullable=False, index=True)
    order_number = Column(String, nullable=False)          # e.g. S30928
    customer_name = Column(String, nullable=False)
    customer_phone = Column(String, nullable=True)
    delivery_address = Column(Text, nullable=True)
    delivery_code = Column(String, nullable=True)           # e.g. B203IN
    salesperson = Column(String, nullable=True)
    odoo_status = Column(String, nullable=True)              # e.g. Officer Approve
    order_date = Column(DateTime, nullable=True)
    cartons_qty = Column(Float, nullable=True)               # total qty / cartons if available

    # --- Local dispatch data (editable) ---
    pull_date = Column(Date, nullable=False, default=date_type.today, index=True)
    sequence = Column(Integer, nullable=False, default=0)    # drag-drop order
    driver_id = Column(UUID(as_uuid=False), ForeignKey("users.id"), nullable=True)
    status = Column(Enum(OrderStatus), nullable=False, default=OrderStatus.pending)
    notes = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    driver = relationship("User", back_populates="orders")
