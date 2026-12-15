"""Antwort für das Bearbeiten-Formular in "Produkte verwalten" (US14). Nur für Mitarbeiter und Admins."""

from pydantic import BaseModel

from app.catalog import admin_service
from app.catalog.models import Product
from app.catalog.schemas import ManagedProductResponse, image_url


class ProductImageItem(BaseModel):
    """Ein Produktbild mit ID (zum Entfernen) und Adresse (zum Anzeigen)."""

    id: int
    url: str


class ProductDetailResponse(ManagedProductResponse):
    """Alle Daten eines Produkts für das Formular, auch die internen Felder."""

    laser_settings: str | None
    cad_template: str | None  # z. B. "SVG" – nur die Art der Datei
    cad_template_url: str | None
    laser_program: str | None
    laser_program_url: str | None
    image_items: list[ProductImageItem]

    @classmethod
    def from_product(cls, product: Product) -> "ProductDetailResponse":
        base = ManagedProductResponse.from_product(product).model_dump()
        return cls(
            **base,
            laser_settings=product.laser_settings,
            cad_template=admin_service.file_name(product.cad_template_path),
            cad_template_url=f"/api/products/{product.id}/cad-template" if product.cad_template_path else None,
            laser_program=admin_service.file_name(product.laser_program_path),
            laser_program_url=f"/api/products/{product.id}/laser-program" if product.laser_program_path else None,
            image_items=[ProductImageItem(id=image.id, url=image_url(image)) for image in product.images],
        )
