"""Endpunkt der Bestellhistorie (US09 Task 1) unter /api/orders. Nur für Angemeldete.

    GET /api/orders    eigene Bestellungen, neueste zuerst     200

Ohne Anmeldung 401 (siehe dependencies.get_current_user).
Eine einzelne Bestellung (GET /api/orders/{id}) und das Anlegen (POST /api/orders) gehören
zum Bestellabschluss (US07 Task 4/5, order_router.py von Sita). Hier gibt es bewusst keinen
zweiten Endpunkt mit derselben Adresse. Die Logik steht in app/orders/history_service.py.
"""

from fastapi import APIRouter, Depends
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

