"""Endpunkte für Kundenbilder (US04) unter /api/images. Alle nur für Angemeldete.

    POST /api/images?product_id=<id>        Bild hochladen (Bild als Body)        201 / 404 / 422
    GET  /api/images/{id}                   Daten zum eigenen Bild                200 / 404
    GET  /api/images/{id}/original          eigenes Originalbild (Datei)          200 / 404
    POST /api/images/{id}/remove-background Hintergrund entfernen (US05)          200 / 404 / 503
    GET  /api/images/{id}/background-removed freigestelltes Bild (Datei, PNG)     200 / 404
    PUT  /api/images/{id}/variant           gewählte Variante speichern (US05)    200 / 404 / 409 / 422
    PUT  /api/images/{id}/selection         Auswahl per Klick, Freistellen (US05) 200 / 404 / 422 / 503

Ohne Anmeldung antworten alle mit 401 (siehe dependencies.get_current_user).
Die Logik steht in app/images/service.py, hier wird nur weitergereicht.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.accounts.dependencies import get_current_user
from app.accounts.models import User
from app.database import get_db
from app.images import selection, service
from app.images.schemas import (
    BackgroundResponse,
    ImageResponse,
    SelectionRequest,
    UploadResponse,
    VariantRequest,
)

router = APIRouter(prefix="/api/images", tags=["Kundenbilder"])


def _http_error(error: service.ImageError) -> HTTPException:
    """Wandelt einen Fehler aus dem Service in eine HTTP-Antwort {"detail": ...} um."""
    return HTTPException(status_code=error.status_code, detail=error.detail)


def _background_response(outcome: service.BackgroundOutcome) -> BackgroundResponse:
    """Antwort nach dem Freistellen (automatisch oder per Auswahl).

    Der Pfad fehlt im model_dump (exclude=True), daher wird er ausdrücklich nachgereicht,
    sonst bliebe background_removed_url leer (gleiches Muster wie beim Upload).
    """
    return BackgroundResponse.model_validate(
        {**ImageResponse.model_validate(outcome.image).model_dump(),
         "background_removed_path": outcome.image.background_removed_path,
         "motif_found": outcome.motif_found,
         "message": outcome.message}
    )


@router.post("", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_image(
    request: Request,
    product_id: int = Query(..., description="Produkt, auf das graviert wird"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Nimmt ein Kundenbild für ein Produkt entgegen.

    Das Bild kommt direkt als Body (nicht als Formular), wie beim Profilbild. So braucht
    FastAPI kein Zusatzpaket (python-multipart). Ist die Datei laut Content-Length zu groß,
    wird sie gar nicht erst gelesen.
    """
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > service.MAX_BYTES:
        raise _http_error(service.ImageValidationError(service.MSG_SIZE))
    content = await request.body()
    try:
        # Prüfung und Speichern laufen im Threadpool, damit der Server bei großen Bildern nicht hängt
        result = await run_in_threadpool(service.upload_image, db, user, product_id, content)
    except service.ImageError as error:
        raise _http_error(error) from error
    return UploadResponse.model_validate(
        {**ImageResponse.model_validate(result.image).model_dump(),
         "quality_warning": result.image.quality_warning,
         "needs_upscale": result.quality.needs_upscale}
    )


@router.get("/{image_id}", response_model=ImageResponse)
def get_image(image_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Daten zu einem eigenen Bild. Fremde Bilder: 404."""
    try:
        return service.get_own_image(db, user, image_id)
    except service.ImageError as error:
        raise _http_error(error) from error


@router.get("/{image_id}/original")
def get_original(image_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Das eigene Originalbild als Datei. Fremde Bilder oder fehlende Datei: 404."""
    try:
        image = service.get_own_image(db, user, image_id)
        content, content_type = service.original_file(image)
    except service.ImageError as error:
        raise _http_error(error) from error
    # Das Original ändert sich nie. Der Browser darf es eine Stunde behalten, statt es bei
    # jedem Klick der Auswahl neu zu laden ("private": nur der eigene Browser, kein Proxy).
    return Response(content=content, media_type=content_type, headers={"Cache-Control": "private, max-age=3600"})


@router.post("/{image_id}/remove-background", response_model=BackgroundResponse)
def remove_background(image_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Erkennt das Hauptmotiv und entfernt den Hintergrund (US05).

    Normales ``def``: FastAPI führt es im Threadpool aus, die KI-Berechnung blockiert den
    Server also nicht. Ohne eindeutiges Motiv antwortet der Endpunkt mit 200 und
    ``motif_found: false`` samt Hinweis. Versagt das Modell, kommt 503; das Original bleibt
    dann gewählt.
    """
    try:
        outcome = service.remove_background_for(db, user, image_id)
    except service.ImageError as error:
        raise _http_error(error) from error
    return _background_response(outcome)


@router.put("/{image_id}/selection", response_model=BackgroundResponse)
def set_selection(
    image_id: int,
    body: SelectionRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Freistellen nach Auswahl per Klick und Pinsel (US05, Erweiterung).

    Der Body enthält die ganze Auswahl, nicht nur den neuen Teil: alle Klicks (``points``)
    und alle Pinselstriche (``strokes``). Jeder Aufruf ersetzt das Freistellbild. Leere
    Listen (beide): wieder die automatische Freistellung.
    Normales ``def``, damit FastAPI es im Threadpool ausführt (die KI rechnet einige Sekunden).

    422 bei mehr als 20 Klicks, mehr als 30 Strichen oder mehr als 500 Punkten je Strich,
    bei Koordinaten außerhalb von 0 bis 1 oder einer Pinselgröße außerhalb von 0 bis 0,2
    (ohne Angabe bis 0 nicht erlaubt) und wenn nach der Auswahl nichts übrig bleibt
    (dann bleibt das Bild unverändert). 503 bei Modellfehler.
    """
    points = [selection.SelectionPoint(x=point.x, y=point.y, keep=point.keep) for point in body.points]
    strokes = [
        selection.Stroke(points=tuple(tuple(p) for p in stroke.points), size=stroke.size, keep=stroke.keep)
        for stroke in body.strokes
    ]
    try:
        outcome = service.apply_selection_for(db, user, image_id, points, strokes)
    except service.ImageError as error:
        raise _http_error(error) from error
    return _background_response(outcome)


@router.get("/{image_id}/background-removed")
def get_background_removed(image_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Das freigestellte Bild als PNG. Fremde Bilder, fehlendes Freistellbild oder fehlende Datei: 404."""
    try:
        image = service.get_own_image(db, user, image_id)
        content, content_type = service.background_removed_file(image)
    except service.ImageError as error:
        raise _http_error(error) from error
    return Response(content=content, media_type=content_type)


@router.put("/{image_id}/variant", response_model=ImageResponse)
def set_variant(
    image_id: int,
    body: VariantRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Speichert, welche Variante der Kunde gewählt hat ("original" oder "background_removed").

    422 bei unbekannter Variante, 409 wenn es kein Freistellbild gibt.
    """
    try:
        image = service.set_variant(db, user, image_id, body.variant)
    except service.ImageError as error:
        raise _http_error(error) from error
    return image
