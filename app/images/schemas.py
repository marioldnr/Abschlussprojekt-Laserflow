"""Antwortformate des Moduls images (was die API zurückgibt)."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from app.images.selection import MAX_POINTS, MAX_STROKE_POINTS, MAX_STROKES


class ImageResponse(BaseModel):
    """Ein Kundenbild, wie das Frontend es sieht.

    Der Speicher-Schlüssel (``original_path``) wird bewusst nicht ausgegeben. Das Frontend
    holt das Bild über ``original_url``, damit die Rechteprüfung immer greift.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    status: str
    created_at: datetime
    # Intern als Text mit "; " getrennt gespeichert, nach außen als Liste (quality_warnings)
    quality_warning: str | None = Field(default=None, exclude=True)
    # Speicher-Schlüssel des Freistellbildes (US05), nach außen nur als background_removed_url
    background_removed_path: str | None = Field(default=None, exclude=True)
    # Gewählte Variante: "original", "background_removed" oder None (noch nicht entschieden)
    chosen_variant: str | None = None

    @computed_field
    @property
    def quality_warnings(self) -> list[str]:
        """Hinweise zu Kontrast und Schärfe. Leer, wenn alles passt."""
        return self.quality_warning.split("; ") if self.quality_warning else []

    @computed_field
    @property
    def original_url(self) -> str:
        """Adresse, unter der der Kunde sein Originalbild abrufen kann."""
        return f"/api/images/{self.id}/original"

    @computed_field
    @property
    def background_removed_url(self) -> str | None:
        """Adresse des freigestellten Bildes, None solange es keines gibt (kein Motiv oder noch nicht geprüft)."""
        if not self.background_removed_path:
            return None
        return f"/api/images/{self.id}/background-removed"


class UploadResponse(ImageResponse):
    """Antwort direkt nach dem Upload: wie ImageResponse, dazu das Ergebnis der Auflösungsprüfung.

    ``needs_upscale`` gibt es nur hier, weil es nicht gespeichert wird (siehe service.UploadResult).
    """

    needs_upscale: bool


class BackgroundResponse(ImageResponse):
    """Antwort nach dem Freistellen (US05): wie ImageResponse, dazu Ergebnis und Hinweis.

    ``motif_found`` sagt, ob ein Freistellbild entstanden ist. ``message`` enthält den Hinweis
    für den Kunden (z. B. bei fehlendem Motiv), sonst None.
    """

    motif_found: bool
    message: str | None


class VariantRequest(BaseModel):
    """Wunsch des Kunden, welche Variante gilt: "original" oder "background_removed"."""

    variant: str


class SelectionPointIn(BaseModel):
    """Ein Klick des Kunden: Lage relativ zum Bild (0 bis 1, Ursprung oben links) und Modus.

    ``keep`` True = behalten (Standard), False = entfernen.
    """

    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    keep: bool = True


class StrokeIn(BaseModel):
    """Ein Pinselstrich des Kunden (US05, Erweiterung): Mittellinie, Pinseldicke und Modus.

    ``points`` sind (x, y)-Paare relativ zum Bild (0 bis 1, Ursprung oben links), höchstens
    MAX_STROKE_POINTS. ``size`` ist der Pinseldurchmesser relativ zur Bildbreite (mehr als 0,
    höchstens 0,2). ``keep`` True = behalten (Standard), False = entfernen.
    """

    points: list[tuple[float, float]] = Field(min_length=1, max_length=MAX_STROKE_POINTS)
    size: float = Field(gt=0, le=0.2)
    keep: bool = True

    @field_validator("points")
    @classmethod
    def _points_inside_image(cls, points: list[tuple[float, float]]) -> list[tuple[float, float]]:
        """Jede Koordinate muss im Bild liegen (0 bis 1). Sonst gibt es 422 mit Feldfehler."""
        for x, y in points:
            if not (0 <= x <= 1 and 0 <= y <= 1):
                raise ValueError("Pinsel-Koordinaten müssen zwischen 0 und 1 liegen.")
        return points


class SelectionRequest(BaseModel):
    """Alle Eingaben der Auswahl (US05, Erweiterung): Klicks und Pinselstriche, jeweils die ganze Liste.

    Die Listen ersetzen den bisherigen Stand, sie sind kein Zusatz. Höchstens MAX_POINTS Klicks
    und MAX_STROKES Striche.
    Leere ``points`` und leere ``strokes`` bedeuten "Zurücksetzen": wieder die automatische Freistellung.
    """

    points: list[SelectionPointIn] = Field(default_factory=list, max_length=MAX_POINTS)
    strokes: list[StrokeIn] = Field(default_factory=list, max_length=MAX_STROKES)
