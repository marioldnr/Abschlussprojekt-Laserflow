# Modul: Kontaktformular und Impressum (USxx)

## Zweck

Besucher und Kunden schicken über das Formular auf `impressum.html` eine Nachricht an das Team.
Die Nachricht geht per E-Mail an laserflow.67@gmail.com (gleiches Postfach wie der Mailserver,
`app/mail.py`). In der Datenbank wird nichts gespeichert.

## Dateien

| Datei | Inhalt |
|---|---|
| `app/contact/router.py` | `POST /api/contact` (200 / 422 / 429), ohne Anmeldung erlaubt |
| `app/contact/service.py` | Prüfen, Bremse (5 Nachrichten in 10 Minuten pro Absender), E-Mail bauen und senden |
| `app/contact/schemas.py` | `ContactRequest`, `ContactResponse` |
| `frontend/impressum.html` | Angaben nach § 5 DDG und das Formular |
| `frontend/js/impressum.js` | Anmeldung prüfen, Formular prüfen und absenden |
| `frontend/js/modules/contact-api.js` | Prüfregeln, Body, Aufruf (ohne DOM, getestet) |
| `frontend/css/impressum.css` | Aussehen des Formulars |

## Regeln

- **Angemeldet:** Name und E-Mail kommen aus dem Konto (Sitzungs-Cookie). Werte aus dem Formular werden ignoriert.
- **Gast:** Name (wie bei der Registrierung) und E-Mail sind Pflicht.
- Nachricht 10 bis 2000 Zeichen, Betreff freiwillig (höchstens 120), Einwilligung zur Datenverarbeitung Pflicht.
- Honeypot-Feld `website`: ausgefüllt → Antwort „gesendet“, aber keine E-Mail.
- Bremse im Arbeitsspeicher (`RateLimiter`): Schlüssel ist das Konto, sonst die IP-Adresse. Nach einem Neustart leer.
- Ohne Zugangsdaten in der `.env` erscheint die E-Mail im Terminal (wie alle E-Mails).

## Tests

`tests/test_contact.py` (Service und Endpunkt), `frontend/tests/contact-api.test.js`.
