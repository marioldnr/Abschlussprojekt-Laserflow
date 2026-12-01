"""Tests für app/orders/invoice_pdf.py (US09 Task 3): Rechnung als PDF, ohne Datenbank.

Geprüft wird die Datei selbst: Aufbau (Header, Objekte, xref), Inhalte (als WinAnsi-Text
im Seiteninhalt), Seitenumbruch und die Hilfsfunktionen für Beträge und Datum.
"""

import re
from datetime import date

import pytest

from app.orders.invoice_pdf import (
    DEMO_NOTICE,
    InvoiceData,
    InvoiceLine,
    fit_text,
    format_date,
    format_euro,
    render_invoice,
    text_width,
    vat_included_cent,
)


def pdf_text(value: str) -> bytes:
    """So steht ein Text im Seiteninhalt: WinAnsi-kodiert, Klammern und Backslash geschützt."""
    raw = value.encode("cp1252")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def make_data(**changes) -> InvoiceData:
    data = {
        "invoice_number": "RE-000042",
        "order_number": "LF-000042",
        "invoice_date": date(2026, 12, 1),
        "order_date": date(2026, 12, 1),
        "payment_label": "PayPal",
        "payment_note": "Bezahlt mit PayPal am 1. Dezember 2026 (Simulation).",
        "billing_lines": ["Anna Muster", "Musterstraße 12a", "90402 Nürnberg", "Deutschland"],
        "shipping_lines": ["Anna Muster", "Musterstraße 12a", "90402 Nürnberg", "Deutschland"],
        "lines": [InvoiceLine("X-Wing Starfighter", 2, 2490), InvoiceLine("Britische Telefonzelle", 1, 1490)],
    }
    data.update(changes)
    return InvoiceData(**data)


def page_count(pdf: bytes) -> int:
    return len(re.findall(rb"/Type /Page\b(?!s)", pdf))


# --------------------------------------------------------------------------- Normalfall


def test_pdf_structure_is_valid():
    pdf = render_invoice(make_data())
    assert pdf.startswith(b"%PDF-1.4")
    assert pdf.rstrip().endswith(b"%%EOF")
    # Die xref-Tabelle zeigt auf die richtigen Stellen: jeder Eintrag beginnt mit "<n> 0 obj"
    start = int(re.search(rb"startxref\n(\d+)", pdf).group(1))
    assert pdf[start:start + 4] == b"xref"
    offsets = [int(o) for o in re.findall(rb"(\d{10}) 00000 n", pdf)]
    for number, offset in enumerate(offsets, start=1):
        assert pdf[offset:].startswith(f"{number} 0 obj".encode())


def test_invoice_contains_all_required_information():
    """Akzeptanzkriterien: Nummer, Datum, Produkte, Mengen, Preise, Gesamtbetrag, Adresse, Demo-Hinweis."""
    pdf = render_invoice(make_data())
    for text in [
        "RE-000042", "LF-000042", "1. Dezember 2026",
        "X-Wing Starfighter", "Britische Telefonzelle",
        "24,90 €", "49,80 €", "14,90 €", "64,70 €",
        "Anna Muster", "Musterstraße 12a", "90402 Nürnberg",
        DEMO_NOTICE, "Bezahlt mit PayPal am 1. Dezember 2026 (Simulation).",
    ]:
        assert pdf_text(text) in pdf, text
    assert b"(2) Tj" in pdf and b"(1) Tj" in pdf  # Mengen


def test_different_shipping_address_is_shown():
    pdf = render_invoice(make_data(shipping_lines=["Ben Holz", "Am Ring 3", "90762 Fürth", "Deutschland"]))
    assert pdf_text("LIEFERADRESSE") in pdf
    assert pdf_text("Ben Holz, Am Ring 3, 90762 Fürth, Deutschland") in pdf


def test_same_shipping_address_is_not_repeated():
    assert pdf_text("LIEFERADRESSE") not in render_invoice(make_data())


def test_vat_is_shown():
    pdf = render_invoice(make_data(lines=[InvoiceLine("Brett", 1, 11900)]))
    assert pdf_text("darin enthaltene MwSt. (19 %)") in pdf
    assert pdf_text("19,00 €") in pdf


# --------------------------------------------------------------------------- Sonderzeichen und Grenzfälle


def test_special_characters_are_escaped_and_encoded():
    pdf = render_invoice(make_data(lines=[InvoiceLine("Schild (groß) \\ Ü-Test", 1, 100)]))
    assert pdf_text("Schild (groß) \\ Ü-Test") in pdf
    assert "€".encode("cp1252") == b"\x80"
    assert b"/Encoding /WinAnsiEncoding" in pdf


def test_unknown_characters_do_not_crash():
    pdf = render_invoice(make_data(lines=[InvoiceLine("Herz ❤ Emoji 😀", 1, 100)]))
    assert pdf.startswith(b"%PDF")


def test_long_names_are_shortened():
    long_name = "Gravurplatte mit eigenem Motiv und einem wirklich sehr langen Namen " * 3
    pdf = render_invoice(make_data(lines=[InvoiceLine(long_name, 1, 100)]))
    assert pdf_text(long_name) not in pdf
    assert "…".encode("cp1252") in pdf


@pytest.mark.parametrize(("count", "pages"), [(0, 1), (1, 1), (18, 1), (30, 2), (60, 3)])
def test_many_lines_continue_on_next_pages(count, pages):
    lines = [InvoiceLine(f"Artikel {i}", 1, 100) for i in range(1, count + 1)]
    pdf = render_invoice(make_data(lines=lines))
    assert page_count(pdf) == pages
    assert pdf.count(pdf_text(DEMO_NOTICE)) == pages  # Demo-Hinweis auf jeder Seite
    assert pdf_text(f"Seite {pages} von {pages}") in pdf
    if count:
        assert pdf_text(f"Artikel {count}") in pdf


def test_empty_invoice_has_zero_total():
    pdf = render_invoice(make_data(lines=[]))
    assert pdf_text("0,00 €") in pdf


# --------------------------------------------------------------------------- Hilfsfunktionen


@pytest.mark.parametrize(
    ("cents", "text"),
    [(0, "0,00 €"), (5, "0,05 €"), (2490, "24,90 €"), (123456, "1.234,56 €"), (100000000, "1.000.000,00 €"), (-150, "-1,50 €")],
)
def test_format_euro(cents, text):
    assert format_euro(cents) == text


def test_format_date():
    assert format_date(date(2026, 3, 9)) == "9. März 2026"
    assert format_date(date(2027, 1, 1)) == "1. Januar 2027"


@pytest.mark.parametrize(("gross", "vat"), [(11900, 1900), (6470, 1033), (0, 0), (1, 0), (100, 16)])
def test_vat_included(gross, vat):
    assert vat_included_cent(gross, 19) == vat


def test_text_width_and_fit():
    assert text_width("", 10) == 0
    assert text_width("W", 10, "bold") > text_width("i", 10)
    assert fit_text("kurz", 200, 10) == "kurz"
    short = fit_text("ein sehr langer Text " * 10, 100, 10)
    assert short.endswith("…")
    assert text_width(short, 10) <= 100
