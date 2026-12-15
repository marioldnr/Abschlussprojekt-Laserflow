"""Endpunkte der Bestellübersicht für Mitarbeiter (US11).

    GET /api/employee/orders?status=open|shipped|cancelled|all   Bestellungen nach Kunde       200 / 401 / 403
    GET /api/employee/orders/{id}/production-files/{file_id}     Produktionsdatei (US08)       200 / 401 / 403 / 404
    GET /api/employee/orders/{id}/production-package             Produktionspaket (US08)       200 / 401 / 403 / 404
    GET /api/employee/orders/{id}/items/{item_id}/image          Kundenbild eines Artikels     200 / 401 / 403 / 404
    PUT /api/employee/orders/{id}/status                         Status ändern/stornieren (US12) 200 / 400 / 401 / 403 / 404

Nur für Mitarbeiter und Admins (require_employee). Logik: overview_service.py.
"""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.accounts.dependencies import require_employee
from app.accounts.models import User
from app.database import get_db
from app.orders import order_service, overview_service, status_service
from app.orders.overview_schemas import OverviewResponse, StatusChangeRequest, StatusChangeResponse

router = APIRouter(prefix="/api/employee/orders", tags=["Bestellübersicht (Mitarbeiter)"])

# Dateien enthalten Kundenbilder: nur im eigenen Browser zwischenspeichern
PRIVATE = {"Cache-Control": "private, no-store"}


def _http_error(error: order_service.OrderError) -> HTTPException:
    return HTTPException(status_code=error.status_code, detail=error.detail)


def _download(content: bytes, content_type: str, filename: str) -> Response:
    return Response(
        content=content,
        media_type=content_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"', **PRIVATE},
    )


@router.get("", response_model=OverviewResponse)
def list_orders(status: str = overview_service.FILTER_OPEN, db: Session = Depends(get_db),
                employee: User = Depends(require_employee)):
    """Bestellungen nach Kunde gruppiert, älteste zuerst. Standard: nur offene."""
    return overview_service.list_orders(db, status)


@router.get("/{order_id}/production-files/{file_id}", response_class=Response)
def get_production_file(order_id: int, file_id: int, db: Session = Depends(get_db),
                        employee: User = Depends(require_employee)):
    try:
        return _download(*overview_service.production_file(db, order_id, file_id))
    except order_service.OrderError as error:
        raise _http_error(error) from error


@router.get("/{order_id}/production-package", response_class=Response)
def get_production_package(order_id: int, db: Session = Depends(get_db), employee: User = Depends(require_employee)):
    try:
        return _download(*overview_service.production_package(db, order_id))
    except order_service.OrderError as error:
        raise _http_error(error) from error


@router.get("/{order_id}/items/{item_id}/image", response_class=Response)
def get_item_image(order_id: int, item_id: int, db: Session = Depends(get_db),
                   employee: User = Depends(require_employee)):
    try:
        content, content_type = overview_service.item_image(db, order_id, item_id)
    except order_service.OrderError as error:
        raise _http_error(error) from error
    return Response(content=content, media_type=content_type, headers=PRIVATE)


MAIL_MESSAGES = {
    "sent": "Status gespeichert. Der Kunde hat eine E-Mail bekommen.",
    "not_sent": "Status gespeichert. Die E-Mail an den Kunden konnte nicht verschickt werden (steht nur im Terminal).",
    "none": "Status gespeichert.",
}


@router.put("/{order_id}/status", response_model=StatusChangeResponse)
def change_status(order_id: int, data: StatusChangeRequest, db: Session = Depends(get_db),
                  employee: User = Depends(require_employee)):
    """Setzt den Status (nur vorwärts) oder storniert. E-Mail an den Kunden bei "in Bearbeitung", "versendet", "storniert"."""
    try:
        result = status_service.change_status(db, order_id, data.status, data.reason)
    except order_service.OrderError as error:
        raise _http_error(error) from error
    return {
        "order": overview_service.order_view(db, result["order"]),
        "mail": result["mail"],
        "message": MAIL_MESSAGES[result["mail"]],
    }
