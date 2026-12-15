# Modul: Bestellübersicht für Mitarbeiter (US11)

**User Story:** Als Mitarbeiter möchte ich alle eingegangenen Bestellungen übersichtlich sehen,
damit ich sie chronologisch abarbeiten kann. (Issue #11)

## Akzeptanzkriterien und Umsetzung

| Kriterium | Umsetzung |
|---|---|
| Chronologisch | Bestellungen älteste zuerst (Datum mit Uhrzeit). Die Kunden-Gruppen stehen in der Reihenfolge ihrer ältesten Bestellung. |
| Gruppiert unter dem Namen des Kunden, mit Anzahl | Eine Karte pro Kunde mit Name, Kundennummer (`K-000042`) und „2 Bestellungen“. |
| Auffächerbar (Artikel, Versandadresse) | Jede Bestellung ist ein `<details>`: Artikel (mit Vorschau des Kundenbilds), Liefer- und Rechnungsadresse, Zahlung, Lieferdatum, Produktion. |
| Produktionsdatei und -paket herunterladen | Download-Knöpfe aus `production_files` und `production_jobs.package_path`. **Abhängigkeit US08:** Solange US08 die Dateien nicht erzeugt, steht dort ein Hinweis statt der Knöpfe. |
| „Konto gelöscht“ | Gruppe „Gelöschter Kunde“ mit rotem Schild „Konto gelöscht“. Der Name aus dem Konto wird nie gezeigt. |

## Filter

`?status=open` (Standard: eingegangen, bezahlt, in Produktion), `shipped`, `cancelled`, `all`.
Die Knöpfe zeigen die Anzahl je Filter.

## Datenschutz bei gelöschten Konten

Die Lieferadresse steht in der Bestellung selbst (Beleg mit Aufbewahrungspflicht, siehe US10) und wird
gebraucht, solange die Bestellung noch versendet werden muss. Bei versendeten oder stornierten Bestellungen
gelöschter Konten wird sie nicht mehr angezeigt (`address_hidden`).

## Endpunkte (nur Mitarbeiter und Admins, sonst 401/403)

| Methode | Pfad | Zweck |
|---|---|---|
| GET | `/api/employee/orders?status=…` | Gruppen und Zähler |
| GET | `/api/employee/orders/{id}/production-files/{file_id}` | Produktionsdatei (SVG/DXF) |
| GET | `/api/employee/orders/{id}/production-package` | Produktionspaket |
| GET | `/api/employee/orders/{id}/items/{item_id}/image` | Kundenbild eines Artikels (gewählte Variante) |

Dateien kommen über `app/storage.py`, Antworten mit `Cache-Control: private, no-store`.

## Dateien

- Backend: `app/orders/overview_service.py`, `overview_router.py`, `overview_schemas.py`, Einbindung in `app/main.py`
- Frontend: `frontend/bestelluebersicht.html`, `js/bestelluebersicht.js`, `js/modules/order-overview-api.js`,
  `css/bestelluebersicht.css`, Menülink „Alle Bestellungen“ in `js/layout.js` (seit US12 so benannt, vorher „Bestellübersicht“)
- Tests: `tests/test_order_overview.py` (pytest), `frontend/tests/order-overview-api.test.js` (`node --test`)

Keine Tabellenänderung, keine Migration (die Tabellen `production_jobs` und `production_files` gibt es schon).
