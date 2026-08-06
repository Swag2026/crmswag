from datetime import date as date_type
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Order, User, UserRole, OrderStatus
from app.schemas import (
    OrderOut, ReorderRequest, AssignDriverRequest,
    UpdateStatusRequest, UpdateNotesRequest, PullOrdersResponse,
)
from app.auth import require_admin_or_warehouse, require_any, get_current_user
from app.odoo_client import get_odoo_client

router = APIRouter(prefix="/api/orders", tags=["orders"])


def _to_out(order: Order) -> OrderOut:
    data = OrderOut.model_validate(order)
    data.driver_name = order.driver.full_name if order.driver else None
    return data


@router.get("/debug/odoo-fields", dependencies=[Depends(require_admin_or_warehouse)])
def debug_odoo_fields(search: str = Query(default="delivery")):
    """Utility endpoint - lists sale.order fields matching a search term,
    to help find the technical name of custom Studio fields."""
    client = get_odoo_client()
    return client.get_all_fields_labeled("sale.order", search)


@router.post("/pull", response_model=PullOrdersResponse, dependencies=[Depends(require_admin_or_warehouse)])
def pull_orders_from_odoo(
    target_date: date_type = Query(default_factory=date_type.today),
    db: Session = Depends(get_db),
):
    """Fetch today's (or given date's) confirmed orders from Odoo and upsert into local DB."""
    client = get_odoo_client()
    odoo_orders = client.fetch_orders_for_date(target_date)

    pulled, updated = 0, 0
    # figure out next sequence number for this date
    max_seq = db.query(Order).filter(Order.pull_date == target_date).count()

    for o in odoo_orders:
        existing = db.query(Order).filter(Order.odoo_order_id == o["odoo_order_id"]).first()
        if existing:
            existing.customer_name = o["customer_name"]
            existing.customer_phone = o["customer_phone"]
            existing.delivery_address = o["delivery_address"]
            existing.delivery_code = o["delivery_code"]
            existing.salesperson = o["salesperson"]
            existing.odoo_status = o["odoo_status"]
            existing.cartons_qty = o["cartons_qty"]
            updated += 1
        else:
            max_seq += 1
            new_order = Order(
                odoo_order_id=o["odoo_order_id"],
                order_number=o["order_number"],
                customer_name=o["customer_name"],
                customer_phone=o["customer_phone"],
                delivery_address=o["delivery_address"],
                delivery_code=o["delivery_code"],
                salesperson=o["salesperson"],
                odoo_status=o["odoo_status"],
                order_date=o["order_date"],
                cartons_qty=o["cartons_qty"],
                pull_date=target_date,
                sequence=max_seq,
                status=OrderStatus.pending,
            )
            db.add(new_order)
            pulled += 1

    db.commit()
    total = db.query(Order).filter(Order.pull_date == target_date).count()
    return PullOrdersResponse(pulled=pulled, updated=updated, total_for_date=total)


@router.get("", response_model=List[OrderOut])
def list_orders(
    target_date: date_type = Query(default_factory=date_type.today),
    db: Session = Depends(get_db),
    user: User = Depends(require_any),
):
    """Admin/warehouse see everything for the date. Drivers see only their own assigned orders."""
    q = db.query(Order).filter(Order.pull_date == target_date)
    if user.role == UserRole.driver:
        q = q.filter(Order.driver_id == user.id)
    q = q.order_by(Order.sequence.asc())
    return [_to_out(o) for o in q.all()]


@router.post("/reorder", dependencies=[Depends(require_admin_or_warehouse)])
def reorder(payload: ReorderRequest, db: Session = Depends(get_db)):
    id_to_seq = {item.id: item.sequence for item in payload.items}
    orders = db.query(Order).filter(Order.id.in_(id_to_seq.keys())).all()
    for o in orders:
        o.sequence = id_to_seq[o.id]
    db.commit()
    return {"ok": True}


@router.patch("/{order_id}/assign-driver", response_model=OrderOut, dependencies=[Depends(require_admin_or_warehouse)])
def assign_driver(order_id: str, payload: AssignDriverRequest, db: Session = Depends(get_db)):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order nahi mila")

    if payload.driver_id:
        driver = db.query(User).filter(User.id == payload.driver_id, User.role == UserRole.driver).first()
        if not driver:
            raise HTTPException(status_code=404, detail="Driver nahi mila")
        order.driver_id = driver.id
        order.status = OrderStatus.assigned
    else:
        order.driver_id = None
        order.status = OrderStatus.pending

    db.commit()
    db.refresh(order)
    return _to_out(order)


@router.patch("/{order_id}/status", response_model=OrderOut)
def update_status(
    order_id: str,
    payload: UpdateStatusRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_any),
):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order nahi mila")

    # Drivers can only update their own orders
    if user.role == UserRole.driver and order.driver_id != user.id:
        raise HTTPException(status_code=403, detail="Ye order tumhe assign nahi hai")

    order.status = payload.status
    db.commit()
    db.refresh(order)
    return _to_out(order)


@router.patch("/{order_id}/notes", response_model=OrderOut, dependencies=[Depends(require_admin_or_warehouse)])
def update_notes(order_id: str, payload: UpdateNotesRequest, db: Session = Depends(get_db)):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order nahi mila")
    order.notes = payload.notes
    db.commit()
    db.refresh(order)
    return _to_out(order)
