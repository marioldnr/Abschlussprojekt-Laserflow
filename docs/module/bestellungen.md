# Bestellungen

> Zuletzt aktualisiert: 01.12.2026 · US09 (Task 1 und 2) · Marcus
> Vorlage nicht verändern – Kopie als `docs/module/<bereich>.md` anlegen. Abschnitte, die (noch) nicht zutreffen, mit „–“ füllen statt löschen.

## Zweck

Ein Kunde sieht seine Bestellungen mit Status und voraussichtlichem Lieferdatum, damit er jederzeit weiß, wann seine Ware ankommt. Dieser Bereich **liest** Bestellungen nur. Angelegt werden sie beim Bestellabschluss (US07 Task 5, #87), der hier später ergänzt wird.

## Zugehörige User Stories

| Story | Titel | Status |
|---|---|---|
| US09 | Bestellhistorie ansehen | in Arbeit (Task 1 Bestellungen abrufen, Task 2 Seite „Meine Bestellungen“ umgesetzt) |
| US07 | Warenkorb und Bestellabschluss | Bestellabschluss (#87) umgesetzt (Sita), siehe `bestellung.md` |
| US09 | Rechnung (Task 3, #94) | umgesetzt (Sita), siehe `rechnung.md` |

## Ablauf

1. Der Kunde ruft seine Bestellungen ab → `GET /api/orders` in `app/orders/history_router.py`.
2. Der Router prüft über `get_current_user`, ob jemand angemeldet ist (sonst 401), und ruft `list_orders()` in `app/orders/history_service.py` auf.
3. Der Service liest alle Bestellungen mit der `user_id` des Kunden aus `orders` (neueste zuerst), dazu die Positionen aus `order_items` und Name und Bild des Produkts aus `products`.
4. Zu jedem Status kommt ein Text und ein Schritt für die Statusleiste (siehe unten).

### Seite „Meine Bestellungen“ (Task 2)

1. Erreichbar über das Benutzermenü oben rechts → „Meine Bestellungen“ (`frontend/bestellungen.html`).
2. Nicht angemeldet → Anmeldefenster aus US03, danach zurück auf die Seite.
3. `js/bestellungen.js` lädt die Bestellungen über `getOrders()` (`js/modules/orders.js`) und zeigt pro Bestellung eine Karte: Bestellnummer (z. B. `LF-000042`), Bestelldatum, Status, Statusleiste (eingegangen → in Bearbeitung → versendet), Lieferdatum, Produkte mit Bild, Zahlungsart und Gesamtbetrag. Darunter (US09 Task 3): „Details ansehen“ (`bestellung.html?id=…`, mit Adressen), „Rechnung ansehen“ (PDF im neuen Tab, dort drucken) und „PDF herunterladen“.
4. Keine Bestellungen → Hinweis „Du hast noch nichts bestellt“ mit Link zum Katalog.

## Wichtige Dateien

| Datei | Aufgabe |
|---|---|
| `app/orders/history_router.py` | Endpunkt für die Liste, reicht nur an den Service weiter |
| `app/orders/history_service.py` | Bestellungen lesen, Status für die Anzeige, Rechteprüfung |
| `app/orders/schemas.py` | `OrderResponse`, `OrderItemResponse` |
| `app/orders/models.py` | Tabellen `orders` und `order_items` (gab es schon, unverändert) |
| `tests/test_order_history.py` | Tests für Service und Endpunkte |
| `frontend/bestellungen.html`, `css/bestellungen.css` | Seite „Meine Bestellungen“ |
| `frontend/js/bestellungen.js` | lädt und zeigt die Bestellungen |
| `frontend/js/modules/orders.js` | Abruf und Hilfsfunktionen (Datum, Statusleiste, Liefertext, Zahlungsart) |
| `frontend/tests/orders.test.js` | Tests für `orders.js` |
| `frontend/js/layout.js` | Link „Meine Bestellungen“ im Benutzermenü (gemeinsame Datei, nur der Link) |

## Endpunkte

Nur für angemeldete Konten, sonst **401**.

| Methode | Pfad | Zweck | Fehlerfälle (Statuscode) |
|---|---|---|---|
| GET | `/api/orders` | eigene Bestellungen, neueste zuerst (leere Liste, wenn keine) | – |

Eine einzelne Bestellung (`GET /api/orders/{id}`, mit Adressen) und das Anlegen (`POST /api/orders`) gehören zum Bestellabschluss (US07, `app/orders/order_router.py`, Sita).

Antwort (eine Bestellung):

```json
{
  "id": 12, "ordered_at": "2026-12-01T10:00:00", "status": "ordered",
  "status_label": "eingegangen", "status_step": 1,
  "expected_delivery": "2026-12-08", "payment_method": "paypal", "total_cent": 4980,
  "order_number": "LF-000012", "invoice_url": "/api/orders/12/invoice",
  "items": [
    {"product_id": 3, "name": "X-Wing", "quantity": 2, "unit_price_cent": 2490,
     "line_total_cent": 4980, "image": "img/produkte/x-wing-1.jpg", "customer_image_id": null}
  ]
}
```

### Status

| In der Datenbank | Anzeige | Schritt in der Statusleiste |
|---|---|---|
| `ordered`, `paid` | eingegangen | 1 |
| `in_production` | in Bearbeitung | 2 |
| `shipped` | versendet | 3 |
| `cancelled` | storniert | 0 (keine Leiste) |

## Datenmodell

- `orders`: eine Zeile pro Bestellung mit `user_id`, `status`, `ordered_at`, `expected_delivery`, `payment_method`, `total_cent` und den kopierten Adressen (`ship_*`, `bill_*`).
- `order_items`: Positionen mit `product_id`, `quantity`, `unit_price_cent` (Preis zum Zeitpunkt der Bestellung) und ggf. `customer_image_id`.

## Bewusste Entscheidungen

- **Eigene Dateien für die Historie** (`history_service.py`, `history_router.py`): Der Bestellabschluss (#87) entsteht parallel bei Sita. So arbeiten wir nicht in derselben Datei.
- **Preis aus `order_items`, nicht aus `products`:** Die Historie zeigt den Preis zum Zeitpunkt der Bestellung, auch wenn sich der Produktpreis später ändert.
- **Status-Übersetzung im Backend:** Das Frontend bekommt Text und Schritt fertig und muss nichts übersetzen. Gespeichert wird weiter der englische Wert.
- **Kein doppelter Endpunkt:** Die einzelne Bestellung (`GET /api/orders/{id}`) kommt aus Sitas `order_router.py`. Die Historie liefert nur die Liste, damit nicht zwei Endpunkte dieselbe Adresse haben (Absprache 01.12.2026).
- **Unbekannter Status → „eingegangen“** statt Fehler, damit die Seite nie abstürzt.
- **Eigene Seite statt Bereich in „Mein Konto“** (Entscheidung 01.12.2026): übersichtlicher, und `konto.html` gehört zu US10.
- **Datum als Kalendertag lesen:** `formatDate()` nimmt nur Jahr-Monat-Tag. Würde man `new Date("2026-12-08")` nehmen, wäre das Mitternacht UTC und könnte je nach Zeitzone einen Tag verrutschen.
- **Statusleiste ohne „storniert“:** Stornierte Bestellungen zeigen nur den Hinweis, keine Leiste.

## Tests

- Ausführen: `python -m pytest tests/test_order_history.py`
- Abgedeckt:
  - **Normalfall:** keine Bestellungen, mehrere Bestellungen neueste zuerst mit Datum, Status, Lieferdatum, Summe, Produkten und Bild; eigenes Kundenbild.
  - **Grenzfälle:** gleicher Zeitpunkt (Reihenfolge nach Nummer), Preis ändert sich nach der Bestellung, alle Statuswerte und ein unbekannter.
  - **Rechte:** ohne Anmeldung 401; ein anderer Kunde sieht die Bestellung nicht in seiner Liste.
  - **Frontend:** `npm test` (in `frontend/`), `orders.test.js` prüft Abruf, Datumsanzeige, Statusleiste, Liefertext und Zahlungsart. Die Seite selbst wurde mit Beispieldaten im Browser geprüft (Desktop und Handy).

## Bekannte Grenzen

- Das Lieferdatum (`expected_delivery`) berechnet der Bestellabschluss beim Bestellen (US09: Bestelldatum + 3 Werktage Produktion + 2 Werktage Versand, `order_service.PRODUCTION_BUSINESS_DAYS` / `SHIPPING_BUSINESS_DAYS`).
- **Keine Rechnungs-E-Mail** (Entscheidung 01.12.2026): Die Rechnung gibt es als PDF in „Meine Bestellungen“ (US09 Task 3, `rechnung.md`).
- **Status ändert sich nicht:** Ohne US12 (Mitarbeiter ändern den Status) bleibt jede Bestellung „eingegangen“.

## So erweiterst du das Modul

- **Neuen Status:** in `STATUS_DISPLAY` in `history_service.py` ergänzen (Text und Schritt), im Docstring von `Order` in `models.py` aufnehmen, Test in `test_status_display` ergänzen.
- **Weiteres Feld anzeigen** (z. B. Lieferadresse): Feld in `OrderResponse` ergänzen und in `_to_response()` füllen, Test anpassen.
