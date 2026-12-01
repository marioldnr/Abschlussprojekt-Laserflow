"""Endpunkte für Kasse und Bestellung (US07 Task 4 und 5) unter /api/orders. Nur für Angemeldete.

    POST /api/orders              Bestellung abschließen                201 / 409 / 422
    GET  /api/orders/{order_id}   eigene Bestellung (Bestätigungsseite)  200 / 404

Ohne Anmeldung antworten beide mit 401 (siehe dependencies.get_current_user).
Die Vorbelegung der Kasse kommt aus vorhandenen Endpunkten: Adresse aus GET /api/account,
Artikel und Summe aus GET /api/cart. Die Logik steht in app/orders/order_service.py.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.accounts.dependencies import get_current_user
from app.accounts.models import User
from app.database import get_db
from app.orders import order_service
from app.orders.order_schemas import OrderCreateRequest, OrderResponse

router = APIRouter(prefix="/api/orders", tags=["Bestellungen"])


def _http_error(error: order_service.OrderError) -> HTTPException:
    """Wandelt einen Fehler aus dem Service in eine HTTP-Antwort {"detail": ...} um."""
    return HTTPException(status_code=error.status_code, detail=error.detail)


@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
def place_order(data: OrderCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Speichert die Bestellung (Status "eingegangen") und leert den Warenkorb.

    422 mit Meldung pro Feld (z. B. "ship_postal_code") bei ungültigen Eingaben,
    409 bei leerem Warenkorb oder nicht mehr bestellbaren Artikeln.
    """
    try:
        order = order_service.place_order(db, user, data.model_dump())
    except order_service.OrderError as error:
        raise _http_error(error) from error
    return order_service.to_response(db, order)


@router.get("/{order_id}", response_model=OrderResponse)
def get_order(order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Eine eigene Bestellung, z. B. für die Bestellbestätigung. Fremde Bestellungen: 404."""
    try:
        order = order_service.get_order(db, user, order_id)
    except order_service.OrderError as error:
        raise _http_error(error) from error
    return order_service.to_response(db, order)
