"""Endpunkte für den Warenkorb (US07 Task 1) unter /api/cart. Alle nur für Angemeldete.

    GET    /api/cart              Warenkorb mit Summen                 200
    POST   /api/cart              Produkt hinzufügen (ggf. mit Bild)   200 / 404 / 409 / 422
    PATCH  /api/cart/{item_id}    Menge ändern (1 bis 20)              200 / 404 / 422
    DELETE /api/cart/{item_id}    Position entfernen                   204 / 404

Ohne Anmeldung antworten alle mit 401 (siehe dependencies.get_current_user).
POST und PATCH geben den ganzen Warenkorb zurück, damit das Frontend nur einmal anzeigen muss.
Die Logik steht in app/orders/cart_service.py.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.accounts.dependencies import get_current_user
from app.accounts.models import User
from app.database import get_db
from app.orders import cart_service
from app.orders.schemas import CartAddRequest, CartQuantityRequest, CartResponse

router = APIRouter(prefix="/api/cart", tags=["Warenkorb"])


def _http_error(error: cart_service.CartError) -> HTTPException:
    """Wandelt einen Fehler aus dem Service in eine HTTP-Antwort {"detail": ...} um."""
    return HTTPException(status_code=error.status_code, detail=error.detail)


@router.get("", response_model=CartResponse)
def get_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Der Warenkorb des angemeldeten Kunden."""
    return cart_service.get_cart(db, user)


@router.post("", response_model=CartResponse)
def add_item(data: CartAddRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Legt ein Produkt in den Warenkorb (gleiches Produkt nochmal: Menge wird erhöht)."""
    try:
        cart_service.add_item(db, user, data.product_id, data.quantity, data.customer_image_id)
    except cart_service.CartError as error:
        raise _http_error(error) from error
    return cart_service.get_cart(db, user)


@router.patch("/{item_id}", response_model=CartResponse)
def set_quantity(
    item_id: int, data: CartQuantityRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Ändert die Menge einer eigenen Position."""
    try:
        cart_service.set_quantity(db, user, item_id, data.quantity)
    except cart_service.CartError as error:
        raise _http_error(error) from error
    return cart_service.get_cart(db, user)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_item(item_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Entfernt eine eigene Position."""
    try:
        cart_service.remove_item(db, user, item_id)
    except cart_service.CartError as error:
        raise _http_error(error) from error
