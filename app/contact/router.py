"""Endpunkt des Kontaktformulars (USxx).

    POST /api/contact   Nachricht an das Team schicken   200 / 422 / 429

Ohne Anmeldung erlaubt. Ist jemand angemeldet (Sitzungs-Cookie), gelten Name und E-Mail aus
dem Konto. Logik: app/contact/service.py.
"""

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.accounts import service as accounts_service
from app.accounts.dependencies import get_session_token
from app.contact import service
from app.contact.schemas import ContactRequest, ContactResponse
from app.database import get_db

router = APIRouter(prefix="/api/contact", tags=["Kontakt"])


@router.post("", response_model=ContactResponse)
def send_message(
    data: ContactRequest,
    request: Request,
    db: Session = Depends(get_db),
    session_token: str | None = Depends(get_session_token),
):
    """Schickt die Nachricht per E-Mail an das Team."""
    user = accounts_service.get_user_by_session(db, session_token)  # None ohne Anmeldung
    client = request.client.host if request.client else "unbekannt"
    try:
        text = service.send_contact_message(user, data.model_dump(), client)
    except service.ContactError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    return ContactResponse(message=text)
