# Modul: Kundenliste für Mitarbeiter (USxx)

**User Story:** Als Mitarbeiter möchte ich eine Liste aller registrierten Kunden mit ihren Stammdaten sehen,
damit ich Bestellungen und Rückfragen schnell dem richtigen Kunden zuordnen kann.

## Akzeptanzkriterien und Umsetzung

| Kriterium | Umsetzung |
|---|---|
| Liste aller registrierten Kunden, Suche und Filter, Stammdaten per Klick | `GET /api/employee/customers?suche=…&status=…` liefert alle Konten mit Rolle `customer` (neueste zuerst) plus Zähler je Status. Suche in Name, E-Mail, PLZ, Ort und Kundennummer. Klick auf eine Zeile → `GET /api/employee/customers/{id}` mit Stammdaten und Bestellungen. |
| Gelöschte Konten bleiben anonymisiert in der Liste, Kennzeichnung „Konto gelöscht“ | Status `deleted`, wenn das Konto deaktiviert oder anonymisiert ist. Name „Gelöschter Kunde“, alle persönlichen Felder `null` – auch wenn die Anonymisierung noch aussteht. Gelöschte Konten sind nur über die Kundennummer suchbar, nicht über alte Namen. |
| Nur für Mitarbeiter und Admins | Beide Endpunkte mit `Depends(require_employee)`: ohne Anmeldung 401, Kunden 403. Der Menülink „Kunden“ erscheint nur für Mitarbeiter und Admins (nur Komfort). |

## Kundennummer

`K-` plus die Benutzer-ID mit sechs Stellen (`K-000042`). Es gibt dafür keine eigene Spalte, also keine Migration.
Die Suche erkennt `K-000042`, `k42` und `42`.

## Status

| Wert | Anzeige | Bedingung |
|---|---|---|
| `active` | Aktiv | aktiv und E-Mail bestätigt |
| `unverified` | E-Mail nicht bestätigt | aktiv, E-Mail noch nicht bestätigt |
| `deleted` | Konto gelöscht | `is_active = false` oder `anonymized_at` gesetzt |

## Dateien

- Backend: `app/accounts/customer_service.py`, `customer_router.py`, `customer_schemas.py`, Einbindung in `app/main.py`
- Frontend: `frontend/kunden.html`, `js/kunden.js`, `js/modules/customer-api.js`, `css/kunden.css`, Menülink in `js/layout.js`
- Tests: `tests/test_customer_list.py` (pytest), `frontend/tests/customer-api.test.js` (`node --test`)

Keine Tabellenänderung, keine Migration.
