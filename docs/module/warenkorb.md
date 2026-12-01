# Warenkorb

> Zuletzt aktualisiert: 01.12.2026 · US07 (Task 1 und 2) · Marcus
> Vorlage nicht verändern – Kopie als `docs/module/<bereich>.md` anlegen. Abschnitte, die (noch) nicht zutreffen, mit „–“ füllen statt löschen.

## Zweck

Der Warenkorb hängt am Kundenkonto statt nur im Browser. Ein angemeldeter Kunde findet ihn nach erneuter Anmeldung und auf jedem Gerät wieder. Er ist die Grundlage für die Kasse und die Bestellung (US07 Task 4 und 5).

## Zugehörige User Stories

| Story | Titel | Status |
|---|---|---|
| US07 | Warenkorb und Bestellabschluss | in Arbeit (Task 1 Warenkorb speichern, Task 2 Warenkorb-Anzeige anbinden umgesetzt) |

## Ablauf

1. Der Kunde legt ein Produkt in den Warenkorb → `POST /api/cart` in `app/orders/cart_router.py`.
2. Der Router prüft über `get_current_user`, ob jemand angemeldet ist (sonst 401), und ruft `add_item()` in `app/orders/cart_service.py` auf.
3. Der Service prüft das Produkt (vorhanden, sichtbar, nicht ausverkauft, kein Produkt mit Kundenbild) und legt eine Zeile in `cart_items` an. Liegt das Produkt schon im Warenkorb, wird nur die Menge erhöht (höchstens 20).
4. Der Router gibt den ganzen Warenkorb zurück (`get_cart()`): Positionen mit Name, Preis, Bild, Zwischensumme und den Gesamtbetrag.

Menge ändern (`PATCH`) und Entfernen (`DELETE`) laufen genauso, aber nur für eigene Positionen.

### Frontend (Warenkorb-Leiste)

1. Jede Seite mit `initCartDrawer()` (Katalog, Startseite, Produktseite) holt beim Laden den Warenkorb über `getCart()` aus `frontend/js/modules/cart-api.js`. Nicht angemeldet (401) → leerer Warenkorb, Zahl am Icon 0, keine Fehlermeldung.
2. Klick auf das Warenkorb-Icon oder „In den Warenkorb“ ohne Anmeldung → Anmeldefenster aus US03 (`requireLogin`), danach geht es auf derselben Seite weiter.
3. Jede Änderung (−, +, Entfernen, Hinzufügen) geht an den Server; die Leiste zeigt danach den Warenkorb, den der Server zurückgibt. Lehnt der Server ab (z. B. ausverkauft), bleibt der alte Stand stehen und die Meldung erscheint oben in der Leiste.
4. Kehrt der Kunde auf den Tab zurück (anderer Tab, anderes Gerät), wird der Warenkorb neu geladen.

## Wichtige Dateien

| Datei | Aufgabe |
|---|---|
| `app/orders/cart_router.py` | Endpunkte, reicht nur an den Service weiter |
| `app/orders/cart_service.py` | Regeln, Summen, Rechteprüfung „nur eigener Warenkorb“, Fehlermeldungen |
| `app/orders/schemas.py` | Ein- und Ausgabeformate, Mengengrenze 1 bis 20 |
| `app/orders/models.py` | Tabelle `cart_items` (gab es schon, unverändert) |
| `tests/test_cart_service.py` | Tests für den Service |
| `tests/test_cart_router.py` | Tests der Endpunkte über HTTP |
| `frontend/js/modules/cart-api.js` | Aufrufe von `/api/cart` im Frontend |
| `frontend/js/modules/cart-drawer.js` | Warenkorb-Leiste: anzeigen, Menge ändern, entfernen, Anmeldefenster |
| `frontend/js/modules/cart.js` | nur noch `MAX_QUANTITY` und Rechenhilfen; `loadCart`/`saveCart` werden nicht mehr benutzt |
| `frontend/tests/cart-api.test.js` | Tests für `cart-api.js` |

## Endpunkte

Alle nur für angemeldete Konten, sonst **401**.

| Methode | Pfad | Zweck | Fehlerfälle (Statuscode) |
|---|---|---|---|
| GET | `/api/cart` | Warenkorb mit Summen | – |
| POST | `/api/cart` | Produkt hinzufügen, Body `{"product_id": 3, "quantity": 2}` (Menge optional, Standard 1) | 404 Produkt fehlt/ausgeblendet, 409 ausverkauft, 422 Produkt braucht ein Kundenbild, 422 Menge nicht 1 bis 20 |
| PATCH | `/api/cart/{item_id}` | Menge ändern, Body `{"quantity": 5}` | 404 Position fehlt oder fremd, 422 Menge nicht 1 bis 20 |
| DELETE | `/api/cart/{item_id}` | Position entfernen | 404 Position fehlt oder fremd |

Antwort von GET, POST und PATCH:

```json
{
  "items": [
    {"id": 1, "product_id": 3, "name": "X-Wing", "price_cent": 2490, "quantity": 2,
     "line_total_cent": 4980, "image": "img/produkte/x-wing-1.jpg", "is_available": true}
  ],
  "item_count": 2,
  "total_cent": 4980
}
```

## Datenmodell

Tabelle `cart_items`: eine Zeile pro Position mit `user_id`, `product_id`, `quantity` und (ab Task 3) `customer_image_id`. Es gibt keine eigene Tabelle „Warenkorb“, der Warenkorb sind alle Zeilen mit der `user_id` des Kunden. Preise werden **nicht** gespeichert, sondern immer aktuell aus `products` gelesen.

## Bewusste Entscheidungen

- **Aktueller Preis im Warenkorb:** Ändert sich der Preis eines Produkts, gilt im Warenkorb der neue Preis. Festgeschrieben wird er erst in der Bestellung (Task 5, `order_items.unit_price_cent`).
- **Gleiches Produkt nochmal = Menge erhöhen**, höchstens 20, wie im Frontend (`addItem` und `MAX_QUANTITY` in `frontend/js/modules/cart.js`).
- **Nicht mehr verfügbare Produkte bleiben sichtbar** (`is_available: false`), statt still zu verschwinden. Der Kunde entfernt sie selbst; die Kasse lässt sie nicht durch.
- **Fremde Positionen geben 404 statt 403**, wie bei den Kundenbildern: So erfährt niemand, ob es eine Position mit dieser Nummer gibt.
- **POST und PATCH geben den ganzen Warenkorb zurück**, damit das Frontend nach jeder Änderung nur einmal neu anzeigen muss.
- **Warenkorb nur mit Anmeldung** (Entscheidung 01.12.2026, Marcus): Ein Warenkorb im Browser vor der Anmeldung wird nicht übernommen. Begründung: einfacher, weniger Fehlerquellen, und laut AGB braucht man für Bestellungen ohnehin ein Konto. Ein alter Browser-Warenkorb (`laserflow.cart` im localStorage) wird beim ersten Laden gelöscht.
- **Minus bei Menge 1 entfernt die Position** (wie vorher im Frontend), weil das Backend nur Mengen ab 1 erlaubt.

## Tests

- Ausführen: `python -m pytest tests/test_cart_service.py tests/test_cart_router.py`
- Abgedeckt:
  - **Normalfall:** leerer Warenkorb, hinzufügen mit Summen und Bild, Menge ändern, entfernen, Warenkorb bleibt nach neuem Laden erhalten.
  - **Ungültige Eingaben:** unbekanntes, ausgeblendetes, ausverkauftes Produkt, Produkt mit Kundenbild, Menge 0, −1 und 21.
  - **Grenzfälle:** Menge wird beim erneuten Hinzufügen auf 20 begrenzt; Produkt wird nachträglich ausverkauft; Preis ändert sich nachträglich.
  - **Rechte:** ohne Anmeldung 401 auf allen Endpunkten; ein anderer Kunde sieht den Warenkorb nicht und kann fremde Positionen weder ändern noch entfernen (404).
  - **Frontend:** `npm test` (in `frontend/`), `cart-api.test.js` prüft die Aufrufe von `/api/cart`, das Verhalten von − und die Erkennung „nicht angemeldet“. Die Leiste selbst (DOM) wird im Browser getestet.

## Bekannte Grenzen

- **Produkte mit Kundenbild** können noch nicht in den Warenkorb (422). Kommt mit US07 Task 3 (bestätigtes Bild aus US06).
- **Seiten ohne `initCartDrawer()`** (z. B. Konto, Anmelden) zeigen am Icon weiter 0.
- **Zur Kasse** ist noch gesperrt (kommt mit US07 Task 4).

## So erweiterst du das Modul

- **Höchstmenge ändern:** `MAX_QUANTITY` in `app/orders/schemas.py` und in `frontend/js/modules/cart.js` gleich setzen, Tests anpassen.
- **Neue Regel beim Hinzufügen** (z. B. Mindestmenge): in `add_item()` prüfen, eigene Fehlerklasse von `CartError` ableiten, Test in `tests/test_cart_service.py`.
