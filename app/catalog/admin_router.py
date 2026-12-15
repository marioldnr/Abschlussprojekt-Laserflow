"""Endpunkte zum Anlegen und Bearbeiten von Produkten (US14). Nur für Mitarbeiter und Admins,
außer den Produktbildern (die braucht der Katalog).

    POST /api/products                          Produkt anlegen (JSON mit Dateien)       201 / 401 / 403 / 422
    GET  /api/products/manage/{id}              alle Daten fürs Bearbeiten               200 / 401 / 403 / 404
    PUT  /api/products/{id}                     Produkt ändern (JSON mit Dateien)        200 / 401 / 403 / 404 / 422
    GET  /api/products/{id}/cad-template        CAD-Vorlage herunterladen                200 / 401 / 403 / 404
    GET  /api/products/{id}/laser-program       Laserprogramm herunterladen              200 / 401 / 403 / 404
    GET  /api/products/images/{image_id}        hochgeladenes Produktbild (öffentlich)   200 / 404

Ausverkauft und Ausblenden gibt es schon in router.py. Ein Löschen gibt es bewusst nicht.
Fehler beim Prüfen: 422 mit {"detail": {"message": "...", "fields": {"name": "...", ...}}}.

Dateien kommen als JSON mit Base64-Inhalt ({"name": "foto.png", "data": "..."}), nicht als
Formular (multipart). So braucht das Projekt kein zusätzliches Paket (python-multipart).
Logik: admin_service.py.
"""

import base64
import binascii

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.accounts.dependencies import require_employee
from app.accounts.models import User
from app.catalog import admin_service, service
from app.catalog.admin_schemas import ProductDetailResponse
from app.database import get_db

router = APIRouter(prefix="/api/products", tags=["Produkte verwalten"])

MSG_FILE_UNREADABLE = "Die Datei konnte nicht gelesen werden. Bitte noch einmal auswählen."


class FileUpload(BaseModel):
    """Eine Datei: Name (für die Endung) und Inhalt als Base64."""

    name: str
    data: str


class ProductForm(BaseModel):
    """Felder des Formulars als Text (geprüft wird in admin_service.validate) plus Dateien."""

    name: str = ""
    description: str = ""
    width_mm: str = ""
    height_mm: str = ""
    depth_mm: str = ""
    price_cent: str = ""
    product_type: str = ""
    engraving_width_mm: str = ""
    engraving_height_mm: str = ""
    laser_settings: str = ""
    images: list[FileUpload] = []
    cad_template: FileUpload | None = None
    laser_program: FileUpload | None = None
    remove_image_ids: list[int] = []  # nur beim Bearbeiten

    def fields(self) -> dict:
        return self.model_dump(exclude={"images", "cad_template", "laser_program", "remove_image_ids"})


def _http_error(error: service.CatalogError) -> HTTPException:
    return HTTPException(status_code=error.status_code, detail=error.detail)


def _upload(file: FileUpload | None, field: str) -> admin_service.Upload | None:
    """FileUpload → Upload. Kaputtes Base64 → 422 am passenden Feld."""
    if file is None:
        return None
    try:
        content = base64.b64decode(file.data, validate=True)
    except (binascii.Error, ValueError) as error:
        raise _http_error(admin_service.ProductValidationError({field: MSG_FILE_UNREADABLE})) from error
    return admin_service.Upload(file.name, content)


def _files(form: ProductForm) -> dict:
    return {
        "images": [_upload(image, "images") for image in form.images],
        "cad": _upload(form.cad_template, "cad_template"),
        "program": _upload(form.laser_program, "laser_program"),
    }


@router.post("", response_model=ProductDetailResponse, status_code=status.HTTP_201_CREATED)
def create_product(form: ProductForm, db: Session = Depends(get_db), employee: User = Depends(require_employee)):
    """Neues Produkt. Sichtbar und verfügbar, sobald es gespeichert ist."""
    try:
        product = admin_service.create_product_with_files(db, form.fields(), **_files(form))
    except service.CatalogError as error:
        raise _http_error(error) from error
    return ProductDetailResponse.from_product(product)


@router.get("/manage/{product_id}", response_model=ProductDetailResponse)
def get_product_detail(product_id: int, db: Session = Depends(get_db), employee: User = Depends(require_employee)):
    """Alle Daten eines Produkts (auch ausgeblendet) für das Bearbeiten-Formular."""
    try:
        return ProductDetailResponse.from_product(service.get_product(db, product_id))
    except service.CatalogError as error:
        raise _http_error(error) from error


@router.put("/{product_id}", response_model=ProductDetailResponse)
def update_product(product_id: int, form: ProductForm, db: Session = Depends(get_db),
                   employee: User = Depends(require_employee)):
    """Produkt ändern. Fehlende Dateien lassen die vorhandenen, wie sie sind."""
    try:
        product = admin_service.update_product(
            db, product_id, form.fields(), remove_image_ids=set(form.remove_image_ids), **_files(form)
        )
    except service.CatalogError as error:
        raise _http_error(error) from error
    return ProductDetailResponse.from_product(product)


def _download(content: bytes, filename: str) -> Response:
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "X-Content-Type-Options": "nosniff"},
    )


@router.get("/{product_id}/cad-template", response_class=Response)
def get_cad_template(product_id: int, db: Session = Depends(get_db), employee: User = Depends(require_employee)):
    try:
        return _download(*admin_service.product_file(db, product_id, "cad"))
    except service.CatalogError as error:
        raise _http_error(error) from error


@router.get("/{product_id}/laser-program", response_class=Response)
def get_laser_program(product_id: int, db: Session = Depends(get_db), employee: User = Depends(require_employee)):
    try:
        return _download(*admin_service.product_file(db, product_id, "program"))
    except service.CatalogError as error:
        raise _http_error(error) from error


@router.get("/images/{image_id}", response_class=Response)
def get_product_image(image_id: int, db: Session = Depends(get_db)):
    """Hochgeladenes Produktbild für Katalog und Produktseite (ohne Anmeldung)."""
    try:
        content, content_type = admin_service.image_file(db, image_id)
    except service.CatalogError as error:
        raise _http_error(error) from error
    return Response(content=content, media_type=content_type,
                    headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"})
