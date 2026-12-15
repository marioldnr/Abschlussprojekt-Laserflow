# Modul: Produkte verwalten (US14)

**User Story:** Als Mitarbeiter möchte ich Produkte hinzufügen, bearbeiten, als ausverkauft markieren und ausblenden,
damit der Katalog immer dem aktuellen Angebot entspricht. (Issue #14)

Grundlage: Liste, „ausverkauft“ und „ausblenden“ gab es schon (US01/US14-Anfang, `app/catalog/router.py`,
`produkte-verwalten.html`). Neu sind Anlegen und Bearbeiten mit Dateien.

## Akzeptanzkriterien und Umsetzung

| Kriterium | Umsetzung |
|---|---|
| Hinzufügen: Name, Produktbilder, Beschreibung, Maße, Preis, Produktart | Knopf „+ Neues Produkt“ öffnet ein Fenster. `POST /api/products` (JSON, Dateien als Base64 – kein zusätzliches Paket nötig). Bilder: PNG/JPG/WebP, je ≤ 5 MB, 1–8 Stück, das erste ist das Titelbild. |
| Mit Kundenbild: CAD-Vorlage mit Gravurbereich und Lasereinstellungen; fertig: vorhandenes Laserprogramm; Material nicht erfasst | Je nach Produktart erscheint der passende Bereich. CAD-Vorlage: SVG/DXF; Gravurbereich (mm, nicht größer als das Produkt); Lasereinstellungen als Text. Laserprogramm: LightBurn, G-Code, SVG, DXF oder ZIP. Alle Dateien ≤ 10 MB. Material steht weiter als Konstante im Frontend. |
| Bearbeiten und ausverkauft markieren | Knopf „Bearbeiten“ → `GET /api/products/manage/{id}` füllt das Fenster, `PUT /api/products/{id}` speichert. Leere Dateifelder lassen vorhandene Dateien; Bilder einzeln entfernen oder neue anhängen. „Als ausverkauft markieren“ wie bisher. |
| Nie löschen, ausblenden nach Sicherheitsabfrage, wieder einblenden | Unverändert: Rückfrage, dann `PUT /api/products/{id}/hidden`. Es gibt keinen Lösch-Endpunkt. |
| Nur Mitarbeiter und Admins | Alle neuen Endpunkte mit `require_employee` (401/403); nur das Ausliefern der Produktbilder ist öffentlich (Katalog). |

## Dateien im Bildspeicher (`app/storage.py`)

`products/<id>/bild-<zufall>.<endung>`, `products/<id>/cad-vorlage-<zufall>.svg|dxf`, `products/<id>/laserprogramm-<zufall>.<endung>`.
Hochgeladene Bilder kommen über `GET /api/products/images/<bild-id>`; `catalog/schemas.image_url` rechnet das um
(auch in Warenkorb, Bestellbestätigung und Bestellhistorie). Demobilder unter `frontend/img/produkte/` bleiben, wie sie sind.
Neue CAD-Vorlage/Laserprogramm ersetzt die alte in der Datenbank, die alte Datei bleibt im Speicher (frühere Bestellungen).
Entfernte Produktbilder werden im Speicher gelöscht. Download für Mitarbeiter: `GET /api/products/{id}/cad-template`, `…/laser-program`.

## Prüfung

Im Browser (`js/modules/product-form.js`) und im Backend (`app/catalog/admin_service.validate`) mit denselben Regeln.
Fehler des Backends: 422 mit `{"detail": {"message": "...", "fields": {"name": "..."}}}`, das Fenster zeigt sie am Feld.

## Dateien

- Backend neu: `app/catalog/admin_service.py`, `admin_router.py`, `admin_schemas.py`
- Backend geändert: `app/catalog/schemas.py` (`image_url`), `app/main.py` (Router), `app/orders/cart_service.py`,
  `order_service.py`, `history_service.py` (Bildadresse über `image_url`)
- Frontend neu: `js/modules/product-form.js`, `js/modules/product-dialog.js`
- Frontend geändert: `produkte-verwalten.html` (Knopf, Fenster), `js/produkte-verwalten.js` (Bearbeiten), `css/produkte-verwalten.css`
- Tests: `tests/test_product_admin.py`, `frontend/tests/product-form.test.js`

Keine Migration: Die Spalten `cad_template_path`, `laser_program_path`, `laser_settings` und der Gravurbereich gab es schon.

## Offen

- Reihenfolge der Bilder ändern (Titelbild wählen) gibt es noch nicht: Das erste vorhandene Bild ist das Titelbild,
  neue Bilder kommen hinten dran.
- Was genau in „Lasereinstellungen“ steht, ist Freitext, bis die Maschine feststeht.
