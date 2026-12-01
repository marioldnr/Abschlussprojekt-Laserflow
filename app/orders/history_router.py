"""Endpunkte der Bestellhistorie (US09 Task 1) unter /api/orders. Nur für Angemeldete.

    GET /api/orders             eigene Bestellungen, neueste zuerst     200
    GET /api/orders/{order_id}  eine eigene Bestellung                  200 / 404

Ohne Anmeldung antworten beide mit 401 (siehe dependencies.get_current_user).
Bestellungen anlegen (POST /api/orders) gehört zum Bestellabschluss (US07 Task 5) und steht
in einem eigenen Router. Die Logik hier steht in app/orders/history_service.py.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.accounts.dependencies import get_current_user
from app.accounts.models import User
from app.database import get_db
from app.orders import history_service
from app.orders.schemas import OrderResponse

router = APIRouter(prefix="/api/orders", tags=["Bestellhistorie"])


@router.get("", response_model=list[OrderResponse])
def list_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Alle Bestellungen des angemeldeten Kunden, neueste zuerst."""
    return history_service.list_orders(db, user)


@router.get("/{order_id}", response_model=OrderResponse)
def get_order(order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Eine eigene Bestellung. Fremde oder unbekannte Bestellungen: 404."""
    try:
        return history_service.get_order(db, user, order_id)
    except history_service.OrderNotFoundError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
