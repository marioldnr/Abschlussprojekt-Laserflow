"""Endpunkt für die Rechnung (US09 Task 3) unter /api/orders. Nur für Angemeldete.

    GET /api/orders/{order_id}/invoice                 PDF im Browser anzeigen (zum Ansehen/Drucken)   200 / 404
    GET /api/orders/{order_id}/invoice?download=true   PDF herunterladen                               200 / 404

Ohne Anmeldung 401 (siehe dependencies.get_current_user). Fremde Bestellungen: 404.
Eigene Datei, damit Bestellabschluss (order_router.py) und Historie (history_router.py)
unverändert bleiben. Die Logik steht in app/orders/invoice_service.py.
"""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.accounts.dependencies import get_current_user
from app.accounts.models import User
from app.database import get_db
from app.orders import invoice_service, order_service

router = APIRouter(prefix="/api/orders", tags=["Rechnungen"])


@router.get("/{order_id}/invoice", response_class=Response)
def get_invoice(
    order_id: int,
    download: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Die Rechnung als PDF. ``download=true`` speichert sie, sonst öffnet der Browser sie."""
    try:
        content, filename = invoice_service.get_invoice_pdf(db, user, order_id)
    except order_service.OrderError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    disposition = "attachment" if download else "inline"
    return Response(
        content=content,
        media_type=invoice_service.INVOICE_CONTENT_TYPE,
        headers={
            "Content-Disposition": f'{disposition}; filename="{filename}"',
            # Rechnungen enthalten Adressen: nicht in fremden Zwischenspeichern ablegen
            "Cache-Control": "private, no-store",
        },
    )
