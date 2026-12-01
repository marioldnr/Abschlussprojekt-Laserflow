"""Rechnung als PDF erzeugen (US09 Task 3) – ohne zusätzliche Bibliothek.

Warum selbst gebaut? Eine PDF-Bibliothek (z. B. fpdf2) wäre eine neue Abhängigkeit in
requirements.txt (gemeinsame Datei). Für eine schlichte Rechnung reichen wenige Bausteine:
Text, Linien und Flächen auf A4-Seiten. Das kann dieses Modul in reinem Python.

So funktioniert ein PDF hier (vereinfacht):
    - Ein PDF besteht aus nummerierten "Objekten" (Katalog, Seitenliste, Seiten, Schriften,
      Seiteninhalte) und am Ende einer Tabelle, wo jedes Objekt in der Datei beginnt (xref).
    - Der Inhalt einer Seite ist eine Folge kurzer Befehle, z. B. "BT /F1 10 Tf 56 700 Td
      (Hallo) Tj ET" = Text "Hallo" in Schrift F1, Größe 10, an Position (56, 700).
    - Koordinaten sind Punkte (1/72 Zoll), Ursprung unten links. A4 = 595 × 842 Punkte.
    - Schriften: die eingebauten PDF-Standardschriften Helvetica und Helvetica-Bold mit
      WinAnsi-Kodierung (cp1252). Damit gehen ä, ö, ü, ß und €, ohne Schriftdatei.

Benutzung:
    pdf_bytes = render_invoice(InvoiceData(...))

Die Daten (InvoiceData) baut invoice_service.py aus der Bestellung. Dieses Modul kennt keine
Datenbank, dadurch ist es einfach zu testen (tests/test_invoice_pdf.py).
"""

from dataclasses import dataclass, field
from datetime import date

# --------------------------------------------------------------------------- Daten


@dataclass
class InvoiceLine:
    """Eine Position der Rechnung. Preise in Cent."""

    name: str
    quantity: int
    unit_price_cent: int

    @property
    def total_cent(self) -> int:
        return self.unit_price_cent * self.quantity


@dataclass
class InvoiceData:
    """Alles, was auf der Rechnung steht.

    ``billing_lines``: Rechnungsadresse, eine Zeile pro Eintrag (Name, Straße, PLZ Ort, Land).
    ``payment_note``: Satz zur Bezahlung, z. B. "Bezahlt mit PayPal am 1. Dezember 2026."
    """

    invoice_number: str
    order_number: str
    invoice_date: date
    order_date: date
    payment_label: str
    payment_note: str
    billing_lines: list[str]
    shipping_lines: list[str]
    lines: list[InvoiceLine] = field(default_factory=list)
    vat_percent: int = 19

    @property
    def total_cent(self) -> int:
        return sum(line.total_cent for line in self.lines)


# Text des Demo-Hinweises (Akzeptanzkriterium US09)
DEMO_NOTICE = "DEMO – keine echte Rechnung. LaserFlow ist ein Schulprojekt, es wurde nichts verkauft."

# --------------------------------------------------------------------------- Formatierung


def format_euro(cents: int) -> str:
    """Betrag deutsch formatiert, z. B. 123456 → "1.234,56 €"."""
    sign = "-" if cents < 0 else ""
    euros, rest = divmod(abs(cents), 100)
    return f"{sign}{euros:,}".replace(",", ".") + f",{rest:02d} €"


_MONTHS = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
           "September", "Oktober", "November", "Dezember")


def format_date(value: date) -> str:
    """Datum deutsch, z. B. "1. Dezember 2026"."""
    return f"{value.day}. {_MONTHS[value.month - 1]} {value.year}"


def vat_included_cent(gross_cent: int, vat_percent: int) -> int:
    """In einem Bruttobetrag enthaltene Mehrwertsteuer, kaufmännisch gerundet.

    Beispiel: 11900 Cent brutto bei 19 % → 1900 Cent MwSt.
    """
    return (gross_cent * vat_percent * 2 + (100 + vat_percent)) // (2 * (100 + vat_percent))


# --------------------------------------------------------------------------- Schrift

# Zeichenbreiten der PDF-Standardschriften (Tausendstel der Schriftgröße) für die
# WinAnsi-Zeichen 32 bis 255. Feste Werte aus den Adobe-Schriftmetriken (AFM), damit
# Preise rechtsbündig stehen und lange Namen gekürzt werden können.
_HELVETICA_WIDTHS = (
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584, 761,
    556, 0, 222, 556, 333, 1000, 556, 556, 333, 1000, 667, 333, 1000, 0, 611, 0,
    0, 222, 222, 333, 333, 350, 556, 1000, 333, 1000, 500, 333, 944, 0, 500, 667,
    278, 333, 556, 556, 556, 556, 260, 556, 333, 737, 370, 556, 584, 333, 737, 333,
    400, 584, 333, 333, 333, 556, 537, 278, 333, 333, 365, 556, 834, 834, 834, 611,
    667, 667, 667, 667, 667, 667, 1000, 722, 667, 667, 667, 667, 278, 278, 278, 278,
    722, 722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722, 722, 667, 667, 611,
    556, 556, 556, 556, 556, 556, 889, 500, 556, 556, 556, 556, 278, 278, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 584, 611, 556, 556, 556, 556, 500, 556, 500,
)
_HELVETICA_BOLD_WIDTHS = (
    278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611,
    975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556,
    333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611,
    611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584, 761,
    556, 0, 278, 556, 500, 1000, 556, 556, 333, 1000, 667, 333, 1000, 0, 611, 0,
    0, 278, 278, 500, 500, 350, 556, 1000, 333, 1000, 556, 333, 944, 0, 500, 667,
    278, 333, 556, 556, 556, 556, 280, 556, 333, 737, 370, 556, 584, 333, 737, 333,
    400, 584, 333, 333, 333, 611, 556, 278, 333, 333, 365, 556, 834, 834, 834, 611,
    722, 722, 722, 722, 722, 722, 1000, 722, 667, 667, 667, 667, 278, 278, 278, 278,
    722, 722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722, 722, 667, 667, 611,
    556, 556, 556, 556, 556, 556, 889, 556, 556, 556, 556, 556, 278, 278, 278, 278,
    611, 611, 611, 611, 611, 611, 611, 584, 611, 611, 611, 611, 611, 556, 611, 556,
)

_FONTS = {"regular": ("F1", "Helvetica", _HELVETICA_WIDTHS), "bold": ("F2", "Helvetica-Bold", _HELVETICA_BOLD_WIDTHS)}


def _encode(text: str) -> bytes:
    """Text → WinAnsi-Bytes. Zeichen, die es dort nicht gibt, werden zu "?"."""
    return text.encode("cp1252", errors="replace")


def text_width(text: str, size: float, style: str = "regular") -> float:
    """Breite eines Texts in Punkten."""
    widths = _FONTS[style][2]
    total = 0
    for code in _encode(text):
        total += widths[code - 32] if 32 <= code <= 255 else 500
    return total * size / 1000


def fit_text(text: str, max_width: float, size: float, style: str = "regular") -> str:
    """Kürzt einen Text mit "…", bis er in ``max_width`` passt."""
    if text_width(text, size, style) <= max_width:
        return text
    while text and text_width(text + "…", size, style) > max_width:
        text = text[:-1]
    return text.rstrip() + "…"


def _escape(data: bytes) -> bytes:
    """Klammern und Backslash in PDF-Texten schützen."""
    return data.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


# --------------------------------------------------------------------------- Seiten zeichnen

PAGE_WIDTH = 595
PAGE_HEIGHT = 842
MARGIN = 56

# Farben als RGB 0..1. Druckfreundlich: dunkler Text, Akzent wie logo-auf-hell.svg (#1f8f8f).
COLOR_TEXT = (0.11, 0.10, 0.09)
COLOR_MUTED = (0.42, 0.40, 0.38)
COLOR_ACCENT = (0.122, 0.561, 0.561)
COLOR_LINE = (0.80, 0.79, 0.77)
COLOR_FILL = (0.95, 0.95, 0.94)
COLOR_DEMO_FILL = (0.93, 0.98, 0.98)


class _Page:
    """Sammelt die Zeichenbefehle einer Seite."""

    def __init__(self):
        self.ops: list[bytes] = []

    def text(self, x, y, value, size=10, style="regular", color=COLOR_TEXT, align="left"):
        if align == "right":
            x -= text_width(value, size, style)
        font = _FONTS[style][0]
        r, g, b = color
        self.ops.append(
            f"BT {r:.3f} {g:.3f} {b:.3f} rg /{font} {size} Tf {x:.2f} {y:.2f} Td (".encode()
            + _escape(_encode(value))
            + b") Tj ET"
        )

    def line(self, x1, y1, x2, y2, width=0.6, color=COLOR_LINE):
        r, g, b = color
        self.ops.append(f"{r:.3f} {g:.3f} {b:.3f} RG {width} w {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S".encode())

    def rect(self, x, y, w, h, color=COLOR_FILL):
        r, g, b = color
        self.ops.append(f"{r:.3f} {g:.3f} {b:.3f} rg {x:.2f} {y:.2f} {w:.2f} {h:.2f} re f".encode())

    def content(self) -> bytes:
        return b"\n".join(self.ops)


def _build_pdf(pages: list[_Page], title: str) -> bytes:
    """Setzt die Seiten zu einer PDF-Datei zusammen (Objekte + xref-Tabelle)."""
    objects: list[bytes] = []

    def add(obj: bytes) -> int:
        objects.append(obj)
        return len(objects)  # Objektnummer (1-basiert)

    catalog_id = add(b"")  # wird unten gefüllt, sobald die Seitenliste feststeht
    pages_id = add(b"")
    font_ids = {
        key: add(f"<< /Type /Font /Subtype /Type1 /BaseFont /{base} /Encoding /WinAnsiEncoding >>".encode())
        for key, (_, base, _) in _FONTS.items()
    }
    fonts = " ".join(f"/{_FONTS[key][0]} {obj_id} 0 R" for key, obj_id in font_ids.items())
    page_ids = []
    for page in pages:
        stream = page.content()
        content_id = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        page_ids.append(
            add(
                f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}] "
                f"/Resources << /Font << {fonts} >> >> /Contents {content_id} 0 R >>".encode()
            )
        )
    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode()
    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode()
    info_id = add(b"<< /Title (" + _escape(_encode(title)) + b") /Producer (LaserFlow) >>")

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R /Info {info_id} 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)


# --------------------------------------------------------------------------- Rechnung

# Spalten der Positionstabelle (x-Position; Zahlen rechtsbündig an ihrem rechten Rand)
_COL_POS = MARGIN
_COL_NAME = MARGIN + 28
_COL_QTY_RIGHT = 370
_COL_UNIT_RIGHT = 460
_COL_SUM_RIGHT = PAGE_WIDTH - MARGIN
_NAME_MAX_WIDTH = _COL_QTY_RIGHT - 40 - _COL_NAME
_ROW_HEIGHT = 22
_TABLE_BOTTOM = 150  # darunter Platz für Summen, Zahlungshinweis und Fußzeile


def _header(page: _Page, data: InvoiceData) -> float:
    """Kopf jeder Seite: Logo-Schriftzug, Titel, Demo-Hinweis. Gibt die nächste y-Position zurück."""
    top = PAGE_HEIGHT - MARGIN
    page.text(MARGIN, top - 22, "Laser", size=24)
    page.text(MARGIN + text_width("Laser", 24), top - 22, "Flow", size=24, style="bold", color=COLOR_ACCENT)
    page.text(MARGIN, top - 38, "Personalisierte Lasergravuren", size=9, color=COLOR_MUTED)
    page.text(PAGE_WIDTH - MARGIN, top - 22, "RECHNUNG", size=20, style="bold", align="right")
    page.text(PAGE_WIDTH - MARGIN, top - 38, data.invoice_number, size=10, color=COLOR_MUTED, align="right")
    page.line(MARGIN, top - 52, PAGE_WIDTH - MARGIN, top - 52, width=1.2, color=COLOR_ACCENT)

    box_y = top - 86
    page.rect(MARGIN, box_y, PAGE_WIDTH - 2 * MARGIN, 24, color=COLOR_DEMO_FILL)
    page.rect(MARGIN, box_y, 3, 24, color=COLOR_ACCENT)
    page.text(MARGIN + 12, box_y + 8.5, fit_text(DEMO_NOTICE, PAGE_WIDTH - 2 * MARGIN - 20, 9, "bold"),
              size=9, style="bold", color=COLOR_ACCENT)
    return box_y - 24


def _addresses_and_meta(page: _Page, data: InvoiceData, y: float) -> float:
    """Rechnungsadresse links, Rechnungsdaten rechts."""
    page.text(MARGIN, y, "RECHNUNGSADRESSE", size=8, style="bold", color=COLOR_MUTED)
    line_y = y - 16
    for index, value in enumerate(data.billing_lines):
        page.text(MARGIN, line_y, fit_text(value, 230, 10.5, "bold" if index == 0 else "regular"),
                  size=10.5, style="bold" if index == 0 else "regular")
        line_y -= 14

    meta = [
        ("Rechnungsnummer", data.invoice_number),
        ("Rechnungsdatum", format_date(data.invoice_date)),
        ("Bestellnummer", data.order_number),
        ("Bestelldatum", format_date(data.order_date)),
        ("Zahlungsart", data.payment_label),
    ]
    label_x = 330
    meta_y = y
    for label, value in meta:
        page.text(label_x, meta_y, label, size=9, color=COLOR_MUTED)
        page.text(PAGE_WIDTH - MARGIN, meta_y, value, size=9.5, style="bold", align="right")
        meta_y -= 15

    ship_y = line_y - 10
    if data.shipping_lines and data.shipping_lines != data.billing_lines:
        page.text(MARGIN, ship_y, "LIEFERADRESSE", size=8, style="bold", color=COLOR_MUTED)
        ship_y -= 14
        page.text(MARGIN, ship_y, fit_text(", ".join(data.shipping_lines), PAGE_WIDTH - 2 * MARGIN, 9), size=9,
                  color=COLOR_MUTED)
        ship_y -= 10
    return min(ship_y, meta_y) - 22


def _table_head(page: _Page, y: float) -> float:
    page.rect(MARGIN, y - 7, PAGE_WIDTH - 2 * MARGIN, 22, color=COLOR_FILL)
    for x, label, align in (
        (_COL_POS + 6, "Pos.", "left"),
        (_COL_NAME, "Artikel", "left"),
        (_COL_QTY_RIGHT, "Menge", "right"),
        (_COL_UNIT_RIGHT, "Einzelpreis", "right"),
        (_COL_SUM_RIGHT - 6, "Summe", "right"),
    ):
        page.text(x, y, label, size=9, style="bold", color=COLOR_MUTED, align=align)
    return y - _ROW_HEIGHT - 2


def _footer(page: _Page, number: int, count: int) -> None:
    page.line(MARGIN, 48, PAGE_WIDTH - MARGIN, 48)
    page.text(MARGIN, 34, "LaserFlow · Schulprojekt · Demo-Rechnung ohne steuerliche oder rechtliche Gültigkeit",
              size=7.5, color=COLOR_MUTED)
    page.text(PAGE_WIDTH - MARGIN, 34, f"Seite {number} von {count}", size=7.5, color=COLOR_MUTED, align="right")


def render_invoice(data: InvoiceData) -> bytes:
    """Erzeugt die Rechnung als PDF.

    Viele Positionen laufen auf weitere Seiten über; jede Seite hat Kopf mit Demo-Hinweis
    und Fußzeile mit Seitenzahl. Summen und Zahlungshinweis stehen auf der letzten Seite.

    Returns:
        Die PDF-Datei als Bytes (beginnt mit "%PDF-").
    """
    pages = [_Page()]
    page = pages[0]
    y = _addresses_and_meta(page, data, _header(page, data))
    y = _table_head(page, y)

    for number, line in enumerate(data.lines, start=1):
        if y < _TABLE_BOTTOM:
            page = _Page()
            pages.append(page)
            y = _table_head(page, _header(page, data) - 6)
        page.text(_COL_POS + 6, y, str(number), size=10, color=COLOR_MUTED)
        page.text(_COL_NAME, y, fit_text(line.name, _NAME_MAX_WIDTH, 10), size=10)
        page.text(_COL_QTY_RIGHT, y, str(line.quantity), size=10, align="right")
        page.text(_COL_UNIT_RIGHT, y, format_euro(line.unit_price_cent), size=10, align="right")
        page.text(_COL_SUM_RIGHT - 6, y, format_euro(line.total_cent), size=10, style="bold", align="right")
        page.line(MARGIN, y - 8, PAGE_WIDTH - MARGIN, y - 8, width=0.4)
        y -= _ROW_HEIGHT

    # Summen und Zahlungshinweis brauchen etwa 80 Punkte über der Fußzeile (y = 60);
    # reicht der Platz nicht, kommen sie auf eine neue Seite.
    if y - 80 < 60:
        page = _Page()
        pages.append(page)
        y = _header(page, data) - 6

    y -= 6
    page.text(_COL_UNIT_RIGHT, y, "Gesamtbetrag", size=11, style="bold", align="right")
    page.text(_COL_SUM_RIGHT - 6, y, format_euro(data.total_cent), size=13, style="bold",
              color=COLOR_ACCENT, align="right")
    y -= 16
    vat = vat_included_cent(data.total_cent, data.vat_percent)
    page.text(_COL_UNIT_RIGHT, y, f"darin enthaltene MwSt. ({data.vat_percent} %)", size=8.5,
              color=COLOR_MUTED, align="right")
    page.text(_COL_SUM_RIGHT - 6, y, format_euro(vat), size=8.5, color=COLOR_MUTED, align="right")
    y -= 34
    page.text(MARGIN, y, data.payment_note, size=10)
    y -= 15
    page.text(MARGIN, y, "Vielen Dank für deine Bestellung!", size=10, color=COLOR_MUTED)

    for number, each in enumerate(pages, start=1):
        _footer(each, number, len(pages))
    return _build_pdf(pages, f"Rechnung {data.invoice_number}")
