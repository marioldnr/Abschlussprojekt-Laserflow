"""Kunde storniert die eigene Bestellung (US12, Zusatz 15.12.2026).

    POST /api/orders/{order_id}/cancel    nur solange "eingegangen"    200 / 400 / 401 / 404

Ohne Anmeldung 401, fremde Bestellungen 404 (wie bei der Rechnung). Eigene Datei, damit
Bestellabschluss (order_router.py) und Historie (history_router.py) unverändert bleiben.
Status ändern dürfen nur Mitarbeiter und Admins (overview_router.py).
Logik: status_service.cancel_by_customer.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.accounts.dependencies import get_current_user
from app.accounts.models import User
from app.database import get_db
from app.orders import order_service, status_service

router = APIRouter(prefix="/api/orders", tags=["Bestellung stornieren"])

MESSAGES = {
    "sent": "Deine Bestellung ist storniert. Du bekommst gleich eine Bestätigung per E-Mail.",
    "not_sent": "Deine Bestellung ist storniert.",
    "none": "Deine Bestellung ist storniert.",
}


class CancelResponse(BaseModel):
    status: str
    status_label: str
    message: str


@router.post("/{order_id}/cancel", response_model=CancelResponse)
def cancel_order(order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Storniert die eigene Bestellung, solange die Gravur noch nicht begonnen hat."""
    try:
        result = status_service.cancel_by_customer(db, user, order_id)
    except order_service.OrderError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    order = result["order"]
    return {
        "status": order.status,
        "status_label": order_service.STATUS_LABELS.get(order.status, order.status),
        "message": MESSAGES[result["mail"]],
    }
