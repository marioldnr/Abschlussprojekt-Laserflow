# Modul: Bestellstatus ändern (US12)

**User Story:** Als Mitarbeiter möchte ich den Bestellstatus aktualisieren, damit Kunden automatisch
informiert werden, ohne dass ich einzeln nachfassen muss. (Issue #12)

## Akzeptanzkriterien und Umsetzung

| Kriterium | Umsetzung |
|---|---|
| Status „eingegangen“, „in Bearbeitung“, „Fertig“, „versendet“; „eingegangen“ automatisch | Werte `ordered` → `in_production` → `finished` (neu) → `shipped`. `ordered` setzt der Bestellabschluss, die anderen der Mitarbeiter in der Bestellübersicht (Knöpfe „Status ändern“). |
| „in Bearbeitung“ → E-Mail | Betreff „Deine LaserFlow-Bestellung LF-… wird bearbeitet“ |
| „versendet“ → E-Mail | Betreff „Deine LaserFlow-Bestellung LF-… ist unterwegs“ |
| „eingegangen“ und „Fertig“ → keine E-Mail | `MAIL_STATUSES` enthält nur `in_production` und `shipped` |
| Status in der Bestellhistorie | Statusleiste in „Meine Bestellungen“ hat jetzt vier Schritte (`history_service.STATUS_DISPLAY`, `orders.js STATUS_STEPS`) |

## Stornieren (Zusatz, Wunsch Sita 15.12.2026)

**Wer darf was:** Status ändern nur Mitarbeiter und Admins. Stornieren dürfen Kunde, Mitarbeiter und Admin.

| Wer | Wann | Wo |
|---|---|---|
| Mitarbeiter, Admin | solange nicht versendet | „Alle Bestellungen“ → „Bestellung stornieren“, optional mit Grund (max. 500 Zeichen), der in die E-Mail an den Kunden kommt |
| Kunde | nur die eigene, solange „eingegangen“ (vor Beginn der Gravur) | „Meine Bestellungen“ → „Bestellung stornieren“ (`POST /api/orders/{id}/cancel`) |

Beide Wege fragen vorher nach, weil sich das nicht rückgängig machen lässt. Der Kunde bekommt jedes Mal
eine E-Mail („… wurde storniert“). Der Grund wird nicht gespeichert, nur verschickt (keine Migration).
Die Bezahlung ist nur simuliert, eine Erstattung gibt es nicht. Danach steht in „Meine Bestellungen“ „storniert“.
Ist die Bestellung schon in Bearbeitung, bekommt der Kunde den Hinweis, sich über das Kontaktformular zu melden.

## Regeln

- Nur vorwärts. Überspringen ist erlaubt (z. B. direkt „versendet“), dann geht nur die E-Mail des neuen Status raus.
- „storniert“ und „versendet“ sind abgeschlossen: keine Änderung mehr. Versendete Bestellungen lassen sich nicht stornieren.
- Der alte Wert `paid` (ältere Testdaten) zählt wie „eingegangen“.
- E-Mails knapp, ohne Adresse und Preise (Entscheidung 20.10.2026), Du-Form.
- Schlägt der Versand fehl (oder ist kein Mailversand eingerichtet), bleibt der Status gespeichert; der Mitarbeiter sieht die Meldung „E-Mail konnte nicht verschickt werden“.
- Anonymisierte Konten bekommen keine E-Mail. Gelöschte, noch nicht anonymisierte Konten bekommen die Versandmitteilung (gehört zur Bestellung).
- Nach „versendet“ oder „storniert“ wird ein gelöschtes Konto anonymisiert, sobald nichts mehr offen ist (US10). „Fertig“ zählt noch als offen.

## Endpunkt

`PUT /api/employee/orders/{id}/status` mit `{"status": "in_production" | "finished" | "shipped" | "cancelled", "reason": "…"}`
(`reason` optional, nur beim Stornieren) – nur Mitarbeiter und Admins. Antwort: die Bestellung wie in der Bestellübersicht, `mail` (`sent` / `not_sent` / `none`) und `message`.
Fehler: 400 (ungültig, rückwärts, abgeschlossen, Grund zu lang), 401, 403, 404.

`POST /api/orders/{id}/cancel` – der angemeldete Kunde storniert seine eigene Bestellung. 400 (schon in Bearbeitung oder storniert), 401, 404 (fremde Bestellung).

## Dateien

- Neu: `app/orders/status_service.py`, `app/orders/cancel_router.py`, `js/modules/order-cancel.js`, `tests/test_order_status.py`, `frontend/tests/order-cancel.test.js`, diese Doku
- Geändert: `overview_service.py`, `overview_router.py`, `overview_schemas.py` (Knöpfe und Endpunkt),
  `order_service.py` (Anzeige „in Bearbeitung“, „Fertig“), `history_service.py` (vier Schritte),
  `account_service.py` (`finished` zählt als offen), `orders/models.py` (Doku),
  Frontend `bestelluebersicht.html/.js/.css` (Seite heißt jetzt „Alle Bestellungen“, auch im Menü), `js/layout.js`, `js/modules/order-overview-api.js`, `js/modules/orders.js` und
  `css/bestellungen.css` (Statusleiste mit vier Schritten, Stornieren), `js/bestellungen.js` (Knopf „Bestellung stornieren“), `app/main.py` (cancel_router), Tests `test_order_history.py`, `orders.test.js`,
  `order-overview-api.test.js`

Keine Migration: `status` ist ein Textfeld, `finished` ist nur ein neuer Wert.
