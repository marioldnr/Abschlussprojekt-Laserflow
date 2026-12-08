"""Eingabe und Antwort des Kontaktformulars (USxx).

Alle Felder als Text mit Standardwert "": Fehlt ein Feld, antwortet der Service mit einer
deutschen Meldung am richtigen Feld statt FastAPI mit einer englischen (wie bei der Kasse).
"""

from pydantic import BaseModel


class ContactRequest(BaseModel):
    """Nachricht aus dem Formular.

    ``name`` und ``email`` werden bei angemeldeten Kunden ignoriert, dann gelten die Kontodaten.
    ``website`` ist ein unsichtbares Feld (Honeypot): Menschen sehen es nicht und lassen es leer,
    einfache Spam-Programme füllen jedes Feld aus.
    """

    name: str = ""
    email: str = ""
    subject: str = ""
    message: str = ""
    consent: bool = False
    website: str = ""


class ContactResponse(BaseModel):
    """Bestätigung für das Formular."""

    message: str
