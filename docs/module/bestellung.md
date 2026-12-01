# Kasse und Bestellung

> Zuletzt aktualisiert: 01.12.2026 · US07 (Task 4 Kassenseite, Task 5 Bestellung abschließen) · Sita
> Vorlage nicht verändern – Kopie als `docs/module/<bereich>.md` anlegen. Abschnitte, die (noch) nicht zutreffen, mit „–“ füllen statt löschen.

## Zweck

Auf der Kasse (`kasse.html`) schließt ein angemeldeter Kunde seine Bestellung ab: Lieferadresse (aus dem Konto vorausgefüllt), auf Wunsch eine andere Rechnungsadresse, Zahlungsart PayPal oder Banküberweisung (nur simuliert). Nach dem Bezahlen wird die Bestellung mit Status „eingegangen“ gespeichert, Adressen und Preise werden festgeschrieben, der Warenkorb ist leer und der Kunde sieht eine Bestellbestätigung mit voraussichtlichem Lieferdatum (`bestellung.html`).

## Zugehörige User Stories

| Story | Titel | Status |
|---|---|---|
| US07 | Warenkorb und Bestellabschluss | Task 4 (Kassenseite) und Task 5 (Bestellung abschließen) umgesetzt; Task 1 und 2 siehe `warenkorb.md`; Task 3 (Kundenbild im Warenkorb) offen |

**Akzeptanzkriterien und wo sie umgesetzt sind**

| Kriterium | Umsetzung |
|---|---|
| Lieferadresse aus dem Kundenkonto vorausgefüllt | `kasse.js` lädt `GET /api/account`, `prefillFromAccount()` in `order-api.js` |
| Andere Rechnungsadresse möglich | Checkbox „Rechnungsadresse ist gleich der Lieferadresse“; abgewählt erscheinen eigene Felder (`bill_…`) |
| Zahlungsart PayPal oder Banküberweisung (simuliert) | Radio-Auswahl; PayPal öffnet ein simuliertes Bezahlfenster, erst danach wird gespeichert; Überweisung zeigt Beispiel-Bankdaten in der Bestätigung |
| Gesamtbetrag wird angezeigt | Zusammenfassung rechts (aus `GET /api/cart`); in der Bestätigung aus der Bestellung |
| Falsche Eingaben verständlich angezeigt | deutsche Meldung unter jedem Feld (Browser und Backend, gleiche Regeln), Sammelhinweis oben |
| Bestellung hat Status „eingegangen“ | `orders.status = "ordered"`, Anzeige über `STATUS_LABELS` → „eingegangen“ |
| Adresse und Preise festgehalten | `ship_*`, `bill_*` und `order_items.unit_price_cent` werden kopiert; Test `test_prices_and_address_do_not_change_later` |
| Warenkorb danach leer | `place_order()` löscht die `cart_items` des Kunden in derselben Transaktion |
| Bestellbestätigung mit voraussichtlichem Lieferdatum | `bestellung.html?id=…`; Lieferdatum = Bestelltag + 3 Werktage Produktion + 2 Werktage Versand (US09) |
| Rechnung nach der Bezahlung (US09 Task 3) | `place_order()` erstellt danach die Rechnung als PDF, Bereich „Rechnung“ in der Bestätigung; siehe `rechnung.md` |

## Ablauf

1. Kunde klickt in der Warenkorb-Leiste auf **Zur Kasse** → `kasse.html`.
2. `kasse.js` prüft die Anmeldung (`requireLogin`, sonst Anmeldefenster aus US03) und lädt parallel Konto und Warenkorb. Leerer Warenkorb → Hinweis mit Link zum Katalog. Nicht mehr bestellbare Artikel → Hinweis, Bestellknopf gesperrt.
3. „Zahlungspflichtig bestellen“: Felder werden im Browser geprüft (`checkoutSchema()`). Bei PayPal öffnet sich das simulierte Bezahlfenster; „Abbrechen“ speichert nichts.
4. `POST /api/orders` → `order_router.place_order` → `order_service.place_order()`:
   1. Eingaben prüfen (`validate_order_input`, Regeln aus `accounts/validation.py`), Fehler → 422 mit Feldnamen wie `ship_postal_code`.
   2. Warenkorb laden: leer → 409; Artikel ausverkauft/ausgeblendet/ohne Kundenbild → 409 mit Produktnamen.
   3. `Order` mit Status `ordered`, kopierten Adressen, Zahlungsart, Gesamtbetrag und Lieferdatum anlegen, je Position ein `OrderItem` mit dem Preis von heute.
   4. Warenkorb löschen, **ein** `commit` für alles.
5. Antwort 201 mit der Bestellung → Weiterleitung auf `bestellung.html?id=<id>&neu=1`.
6. `bestellung.js` lädt `GET /api/orders/{id}` und zeigt Bestellnummer, Status, Lieferdatum, Adressen, Zahlungsart (bei Überweisung die Bankdaten) und die Artikel.

## Wichtige Dateien

| Datei | Aufgabe |
|---|---|
| `app/orders/order_router.py` | Endpunkte, reicht nur an den Service weiter |
| `app/orders/order_service.py` | Prüfung, Bestellung anlegen, Warenkorb leeren, Lieferdatum, Antwort für die Bestätigung |
| `app/orders/order_schemas.py` | Ein- und Ausgabeformate |
| `app/orders/models.py` | Tabellen `orders`, `order_items` (gab es schon, **unverändert**) |
| `app/main.py` | bindet `order_router` ein |
| `tests/test_order_service.py`, `tests/test_order_router.py` | Backend-Tests |
| `frontend/kasse.html`, `js/kasse.js` | Kassenseite |
| `frontend/bestellung.html`, `js/bestellung.js` | Bestellbestätigung |
| `frontend/css/kasse.css` | Styles beider Seiten (baut auf `shop.css` auf) |
| `frontend/js/modules/order-api.js` | API-Aufrufe und Hilfen ohne DOM (Schema, Vorbelegung, Body, Feldfehler, Datum) |
| `frontend/tests/order-api.test.js` | Tests für `order-api.js` |
| `frontend/js/modules/cart-drawer.js` | „Zur Kasse“ ist jetzt ein Link auf `kasse.html` (einzige Änderung) |

## Endpunkte

Alle nur für angemeldete Konten, sonst **401**.

| Methode | Pfad | Zweck | Fehlerfälle (Statuscode) |
|---|---|---|---|
| POST | `/api/orders` | Bestellung abschließen | 422 Feldfehler, 409 Warenkorb leer, 409 Artikel nicht bestellbar |
| GET | `/api/orders/{order_id}` | eigene Bestellung (Bestätigung) | 404 fehlt oder fremd |

Body von POST:

```json
{
  "shipping": {"first_name": "Anna", "last_name": "Muster", "street": "Musterstraße",
               "house_number": "12a", "postal_code": "90402", "city": "Nürnberg"},
  "billing_same_as_shipping": true,
  "billing": null,
  "payment_method": "paypal"
}
```

Feldfehler (422) im selben Format wie bei „Mein Konto“: `{"detail": [{"loc": ["body", "ship_postal_code"], "msg": "Bitte gib eine Postleitzahl mit fünf Ziffern ein."}]}`. Die Feldnamen (`ship_…`, `bill_…`, `payment_method`) sind genau die `name`-Attribute im Kassenformular.

Antwort (201 bzw. 200), gekürzt:

```json
{
  "id": 42, "order_number": "LF-000042", "status": "ordered", "status_label": "eingegangen",
  "ordered_at": "2026-12-01T10:40:00", "expected_delivery": "2026-12-08",
  "payment_method": "paypal", "payment_label": "PayPal", "total_cent": 6470, "item_count": 3,
  "billing_same_as_shipping": true,
  "shipping": {"first_name": "Anna", "last_name": "Muster", "street": "Musterstraße 12a",
               "postal_code": "90402", "city": "Nürnberg", "country": "Deutschland"},
  "billing": {"…": "wie shipping"},
  "items": [{"product_id": 1, "name": "X-Wing", "quantity": 2, "unit_price_cent": 2490,
             "line_total_cent": 4980, "image": "img/produkte/x-wing-1.webp"}]
}
```

## Datenmodell

Keine neue Tabelle, keine Migration. Genutzt werden `orders` und `order_items` aus der Startstruktur:

- `orders.status = "ordered"` (Anzeige „eingegangen“), `payment_method` = `"paypal"` oder `"bank_transfer"`, `expected_delivery`, `total_cent`.
- `ship_*` und `bill_*`: Kopie der Adressen (Straße mit Hausnummer in einem Feld, wie in `addresses`).
- `order_items.unit_price_cent`: Preis zum Zeitpunkt der Bestellung; `customer_image_id` wird aus dem Warenkorb übernommen (für Task 3).

## Bewusste Entscheidungen

- **Lieferdatum = Bestelltag + 3 Werktage Produktion + 2 Werktage Versand** (Mo–Fr, laut US09; Absprache mit Marcus 01.12.2026). Feiertage zählen noch als Werktag. Konstanten `PRODUCTION_BUSINESS_DAYS`, `SHIPPING_BUSINESS_DAYS`, `DELIVERY_BUSINESS_DAYS`.
- **Nur Lieferungen innerhalb Deutschlands** (Entscheidung 01.12.2026, Sita): PLZ muss fünfstellig sein, das Land ist fest „Deutschland“ und wird auf der Kasse angezeigt. Für Ausland bräuchte es ein Länderfeld (Migration).
- **Lieferadresse vorausgefüllt, aber änderbar.** Änderungen gelten nur für diese Bestellung, das Konto bleibt unverändert.
- **Status bleibt „eingegangen“, auch bei PayPal.** Die Story verlangt diesen Status nach dem Bezahlen; der Wert `paid` wird (noch) nicht gesetzt.
- **Bezahlung nur simuliert** (CLAUDE.md, Abschnitt 6). PayPal: simuliertes Fenster vor dem Speichern. Überweisung: Beispiel-Bankdaten mit Bestellnummer als Verwendungszweck.
- **Bestellung und Leeren des Warenkorbs in einer Transaktion.** Ein zweiter Klick auf „Bestellen“ findet einen leeren Warenkorb (409), es entsteht keine doppelte Bestellung.
- **Preise kommen beim Bestellen aus `products`, nie aus dem Browser.** Was der Browser anzeigt, ist nur Anzeige.
- **Fremde Bestellungen geben 404 statt 403**, wie beim Warenkorb.
- **Zahlungsart wird in `kasse.js` separat gelesen**, weil `readValues()` und `enableLiveValidation()` aus `form.js` keine Radio-Knöpfe können (siehe Bekannte Grenzen).
- **Button-Text „Zahlungspflichtig bestellen“**, wie im Online-Handel üblich.

## Tests

- Ausführen: `python -m pytest tests/test_order_service.py tests/test_order_router.py` (alle: `python -m pytest`); Frontend: `npm test` im Ordner `frontend/`.
- Abgedeckt:
  - **Normalfall:** Bestellung mit Summen, Status, Lieferdatum, kopierten Adressen und Preisen; Warenkorb danach leer; abweichende Rechnungsadresse; Banküberweisung; Bestätigung erneut abrufbar.
  - **Ungültige Eingaben:** ungültige und leere Felder (mit `ship_`/`bill_`-Namen), Rechnungsadresse nur geprüft, wenn abweichend, unbekannte/fehlende Zahlungsart, ausländische PLZ, leerer Body mit deutschen Meldungen; bei Fehlern wird nichts gespeichert.
  - **Grenzfälle:** leerer Warenkorb, ausverkauftes oder ausgeblendetes Produkt, Produkt mit Kundenbild ohne Bild, doppeltes Absenden, Werktage über das Wochenende, 0 Werktage, Preis- und Adressänderung nach der Bestellung.
  - **Rechte:** ohne Anmeldung 401; fremde Bestellung 404; nur der eigene Warenkorb wird bestellt.
  - **Frontend (`order-api.test.js`):** Vorbelegung, Body, Prüfschema, Feldfehler, nicht bestellbare Artikel, Datumsformat, Endpunkte.
  - Die Seiten selbst (DOM) wurden im Browser durchgeklickt: Fehleranzeige, PayPal-Fenster, Überweisung mit abweichender Rechnungsadresse, leerer Warenkorb, ausverkaufter Artikel, Handy-Ansicht.

## Bekannte Grenzen

- **`form.js` kann keine Radio-Knöpfe** (`readValues` liefert immer den Wert des letzten Knopfs, `enableLiveValidation` bricht bei einer Radio-Gruppe ab). Gemeinsame Datei, deshalb hier umgangen statt geändert; Vorschlag als eigenes Issue.
- **Produktname und Bild in der Bestätigung kommen aus `products`**, weil `order_items` keinen Namen speichert. Wird ein Produkt später umbenannt, zeigt eine alte Bestellung den neuen Namen (Preis bleibt richtig). Lösung wäre eine Spalte `product_name` (Migration, Team-Absprache).
- **Versandkosten** gibt es noch nicht; Gesamtbetrag = Summe der Artikel. Die Warenkorb-Leiste schreibt weiter „zzgl. Versand“ (Text in `cart-drawer.js`), das sollte das Team vereinheitlichen.
- **Keine Bestellbestätigung per E-Mail** und noch keine Seite „Meine Bestellungen“ (eigene Story).
- **Feiertage** werden beim Lieferdatum nicht berücksichtigt.
- **Kundenbild-Produkte** sind erst bestellbar, wenn US07 Task 3 das Bild im Warenkorb setzt.

## So erweiterst du das Modul

- **Neue Zahlungsart:** in `PAYMENT_METHODS` (`order_service.py`) und in `order-api.js` ergänzen, Radio-Knopf in `kasse.html`, Anzeige in `bestellung.js`, Tests anpassen.
- **Lieferzeit ändern:** `DELIVERY_BUSINESS_DAYS` in `order_service.py`, Test `test_add_business_days_skips_weekends` anpassen.
- **Neue Prüfregel für Adressen:** in `app/accounts/validation.py` und `frontend/js/modules/validation.js` (gemeinsame Regeln, Absprache), dann greift sie auch hier.
- **Status ändern (z. B. später „bezahlt“):** Wert muss in der Liste im Docstring von `orders.models.Order` stehen; Anzeige über `STATUS_LABELS`.
