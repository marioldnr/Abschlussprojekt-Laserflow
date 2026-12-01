# Rechnung

> Zuletzt aktualisiert: 01.12.2026 · US09 (Task 3, #94) · Sita
> Vorlage nicht verändern – Kopie als `docs/module/<bereich>.md` anlegen. Abschnitte, die (noch) nicht zutreffen, mit „–“ füllen statt löschen.

## Zweck

Nach dem Bestellabschluss (also nach der simulierten Bezahlung) wird automatisch eine einfache Rechnung als PDF erstellt und in der Bestellung gespeichert. Der Kunde kann sie jederzeit unter „Meine Bestellungen“ und auf der Bestellbestätigung ansehen, drucken oder herunterladen. Die Rechnung ist ausdrücklich als **Demo** gekennzeichnet.

## Zugehörige User Stories

| Story | Titel | Status |
|---|---|---|
| US09 | Bestellhistorie ansehen | Task 3 (Rechnung) umgesetzt; Task 1 und 2 siehe `bestellungen.md` |

**Akzeptanzkriterien und wo sie umgesetzt sind**

| Kriterium | Umsetzung |
|---|---|
| Bestellnummer, Datum, Produkte, Mengen, Preise, Gesamtbetrag, Rechnungsadresse | `invoice_service.build_invoice_data()` aus der Bestellung, gezeichnet in `invoice_pdf.render_invoice()`; zusätzlich Rechnungsnummer, Zahlungsart, enthaltene MwSt. und (falls abweichend) die Lieferadresse |
| Hinweis, dass es eine Demo ist | Kasten oben auf jeder Seite (`DEMO_NOTICE`) und Fußzeile „Demo-Rechnung ohne steuerliche oder rechtliche Gültigkeit“ |
| Rechnung wird in der Bestellung gespeichert und bei der Bestellübersicht angezeigt | Spalten `orders.invoice_path` und `orders.invoice_created_at`; Links „Rechnung ansehen“ / „PDF herunterladen“ in `bestellungen.html` und `bestellung.html` |
| Rechnung wird nach der Bezahlung erstellt | `order_service.place_order()` ruft nach dem Speichern der Bestellung `invoice_service.create_invoice_safely()` auf |
| ~~Rechnung per E-Mail~~ | **Gestrichen** (Entscheidung 01.12.2026, Sita): keine E-Mail, Rechnung nur im Konto. Story/Issue #94 bitte entsprechend anpassen. |

## Ablauf

1. Kunde schließt die Bestellung ab (`POST /api/orders`, siehe `bestellung.md`).
2. Nach dem Speichern der Bestellung ruft `place_order()` `create_invoice_safely()` auf.
3. `create_invoice()` stellt die Daten aus der Bestellung zusammen, erzeugt das PDF (`invoice_pdf.py`), legt es über `app/storage.py` unter `invoices/RE-000042.pdf` ab (Neon-Bildspeicher bzw. lokal `uploads/`) und speichert Schlüssel und Zeitpunkt in der Bestellung.
4. Klappt das nicht (Speicher nicht erreichbar), bleibt die Bestellung trotzdem gültig; der Fehler steht im Log.
5. Der Kunde ruft `GET /api/orders/{id}/invoice` auf (Link in „Meine Bestellungen“ oder in der Bestätigung). Fehlt die Rechnung oder die Datei, wird sie jetzt erzeugt und gespeichert. Ist der Speicher weiterhin nicht erreichbar, wird sie trotzdem angezeigt (nur nicht gespeichert).
6. Ohne `?download=true` öffnet der Browser das PDF (ansehen, drucken), mit `?download=true` wird es als `Rechnung-RE-000042.pdf` gespeichert.

## Wichtige Dateien

| Datei | Aufgabe |
|---|---|
| `app/orders/invoice_pdf.py` | PDF-Erzeugung in reinem Python (keine neue Abhängigkeit), Formatierung von Beträgen und Datum |
| `app/orders/invoice_service.py` | Daten aus der Bestellung, speichern, abrufen, Nachholen bei Fehlern |
| `app/orders/invoice_router.py` | Endpunkt `GET /api/orders/{id}/invoice` |
| `app/orders/models.py` | neue Spalten `invoice_path`, `invoice_created_at` in `orders` |
| `alembic/versions/5b2e9c41a7d3_rechnung_in_bestellung.py` | Migration für die zwei Spalten |
| `app/orders/order_service.py` | erstellt die Rechnung nach `place_order()`; `invoice_url` in der Antwort; Lieferzeit jetzt als 3 + 2 Werktage |
| `app/orders/history_service.py`, `app/orders/schemas.py` | Historie liefert zusätzlich `order_number` und `invoice_url` (mit Marcus abgesprochen) |
| `app/main.py` | bindet `invoice_router` ein |
| `frontend/js/bestellungen.js`, `js/modules/orders.js`, `css/bestellungen.css` | Bestellnummer als Überschrift, Links „Details ansehen“, „Rechnung ansehen“, „PDF herunterladen“; Zahlungsart `bank_transfer` |
| `frontend/bestellung.html`, `js/bestellung.js`, `js/modules/order-api.js`, `css/kasse.css` | Bereich „Rechnung“ in der Bestellbestätigung, `invoiceUrl()` |
| `tests/test_invoice_pdf.py`, `test_invoice_service.py`, `test_invoice_router.py` | Tests |

## Endpunkte

Nur für angemeldete Konten, sonst **401**.

| Methode | Pfad | Zweck | Fehlerfälle (Statuscode) |
|---|---|---|---|
| GET | `/api/orders/{id}/invoice` | Rechnung als PDF im Browser (`Content-Disposition: inline`) | 404 Bestellung fehlt oder fremd, 422 ungültige ID |
| GET | `/api/orders/{id}/invoice?download=true` | Rechnung herunterladen (`attachment`) | wie oben |

Antwort: `application/pdf`, `Cache-Control: private, no-store` (enthält Adressen). In `GET /api/orders` (Historie) und `GET`/`POST /api/orders/{id}` steht die Adresse als `invoice_url`.

## Datenmodell

Neue Spalten in `orders` (Migration `5b2e9c41a7d3`, Team-Entscheidung 01.12.2026):

- `invoice_path` (Text, leer erlaubt): Schlüssel der PDF-Datei im Speicher, z. B. `invoices/RE-000042.pdf`. In der Datenbank steht nur der Pfad, nie die Datei.
- `invoice_created_at` (Zeitpunkt, leer erlaubt): wann die Rechnung erstellt wurde; das Rechnungsdatum auf dem PDF.

Rechnungsnummer `RE-000042` = gleiche Zahl wie die Bestellnummer `LF-000042` (eine Rechnung pro Bestellung).

## Bewusste Entscheidungen

- **Keine E-Mail** (Sita, 01.12.2026) – wie schon am 20.10. besprochen: Rechnungen nur im Konto.
- **Eigener PDF-Generator statt Bibliothek:** keine Änderung an `requirements.txt` (gemeinsame Datei). Er nutzt die Standardschriften Helvetica/Helvetica-Bold mit WinAnsi-Kodierung (ä, ö, ü, ß, €). Zeichen außerhalb davon (z. B. Emojis) werden zu „?“.
- **Rechnung aus den Daten der Bestellung:** kopierte Rechnungsadresse und festgeschriebene Preise. Ändern Kunde oder Produkt später etwas, bleibt die Rechnung gleich, auch wenn sie neu erzeugt werden muss (Rechnungsdatum bleibt `invoice_created_at`).
- **Bestellung scheitert nie an der Rechnung:** Fehler beim Erzeugen/Speichern werden geloggt, die Rechnung wird beim ersten Abruf nachgeholt.
- **Bei Banküberweisung** steht ein Zahlungsziel von 14 Tagen mit Verwendungszweck auf der Rechnung, bei PayPal „bezahlt am … (Simulation)“. Erstellt wird die Rechnung in beiden Fällen direkt nach dem Bestellabschluss.
- **MwSt.:** Preise sind Bruttopreise; die Rechnung zeigt die darin enthaltene MwSt. mit 19 % (Annahme für die Demo).
- **Fremde Rechnungen geben 404**, wie bei Bestellungen und Warenkorb.
- **Ansehen = Drucken:** Der Browser öffnet das PDF in einem neuen Tab; dort kann man es drucken. Kein eigener Druck-Knopf, weil Browser das Drucken eingebetteter PDFs sehr unterschiedlich behandeln.

## Tests

- Ausführen: `python -m pytest tests/test_invoice_pdf.py tests/test_invoice_service.py tests/test_invoice_router.py` (alle: `python -m pytest`); Frontend: `npm test` in `frontend/`.
- Abgedeckt:
  - **Normalfall:** Rechnung wird beim Bestellen erstellt und gespeichert; enthält alle Pflichtangaben und den Demo-Hinweis; abweichende Rechnungs- und Lieferadresse; Banküberweisung mit Verwendungszweck; Ansehen (inline) und Herunterladen (attachment); Links in Bestellung und Historie.
  - **Festgeschrieben:** Preis- und Adressänderung nach der Bestellung ändern die Rechnung nicht; neu erzeugte Rechnung behält ihr Datum.
  - **Fehler und Grenzfälle:** Speicher fällt beim Bestellen aus (Bestellung bleibt gültig, Rechnung wird nachgeholt), Speicher bleibt aus (Rechnung wird trotzdem angezeigt), Sonderzeichen und Klammern, unbekannte Zeichen, sehr lange Produktnamen, 0 bis 60 Positionen mit Seitenumbruch, Beträge bis 1 Mio. €, MwSt.-Rundung.
  - **Rechte:** ohne Anmeldung 401, fremde oder unbekannte Bestellung 404, ungültige ID 422.
  - **Frontend:** `orders.test.js` (Rechnungs-Links, Überschrift, Zahlungsart), `order-api.test.js` (`invoiceUrl`). Seiten mit Beispieldaten im Browser geprüft (Desktop und Handy), PDF-Ansicht als Bild geprüft.

## Bekannte Grenzen

- **Migration muss in Neon eingespielt werden**, sonst findet die App die neuen Spalten nicht: `alembic upgrade head` direkt nach dem Merge, nach Absprache im Team.
- Produktnamen auf der Rechnung kommen aus `products` (siehe `bestellung.md`, Bekannte Grenzen).
- Kein Logo als Bild im PDF, nur der Schriftzug „LaserFlow“.
- Feiertage beim Lieferdatum und Zahlungsziel werden nicht berücksichtigt.

## So erweiterst du das Modul

- **Text oder Aufbau der Rechnung ändern:** `render_invoice()` und die Hilfsfunktionen in `invoice_pdf.py`; mit einem Test in `test_invoice_pdf.py` prüfen, ob der Text im PDF steht (`pdf_text()`).
- **Neues Feld auf der Rechnung:** in `InvoiceData` ergänzen, in `build_invoice_data()` füllen, in `render_invoice()` zeichnen.
- **Rechnung später doch per E-Mail:** `get_invoice_pdf()` liefert die Bytes; `app/mail.py` müsste dafür Anhänge können (gemeinsamer Baustein, Team-Absprache).
