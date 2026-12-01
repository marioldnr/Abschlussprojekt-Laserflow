# Bild-Upload

> Zuletzt aktualisiert: 01.12.2026 · US04 (Task 1 bis 4) · Marcus
> Vorlage nicht verändern – Kopie als `docs/module/<bereich>.md` anlegen. Abschnitte, die (noch) nicht zutreffen, mit „–“ füllen statt löschen.

## Zweck

Kunden laden ein eigenes Bild hoch, das auf ein Produkt graviert werden soll. Das Modul prüft die Datei (Typ und Größe) und die Bildqualität (Auflösung hart, Kontrast und Schärfe als Warnung), speichert das Original im Bildspeicher und legt dazu einen Eintrag in `customer_images` an. Jeder Kunde sieht nur seine eigenen Bilder.

## Zugehörige User Stories

| Story | Titel | Status |
|---|---|---|
| US04 | Bild hochladen und prüfen | in Arbeit (Task 1 Upload, Task 2 Dateiprüfung, Task 3 Bildqualität und Task 4 Oberfläche umgesetzt) |

## Ablauf

1. Der Kunde schickt das Bild als Body an `POST /api/images?product_id=<id>` (`app/images/router.py`).
2. Der Router prüft über `get_current_user`, ob jemand angemeldet ist (sonst 401). Ist die Datei laut `Content-Length` größer als 5 MB, bricht er sofort ab, ohne sie zu lesen.
3. Der Router ruft `upload_image()` in `app/images/service.py` auf. Der Service:
   1. prüft, ob es das Produkt gibt und ob es sichtbar ist (sonst 404),
   2. prüft, ob das Produkt einen Gravurbereich hat (sonst 404 „Für dieses Produkt ist kein Bild-Upload möglich.“),
   3. prüft die Datei mit `validate_file()`: nicht leer, höchstens 5 MB, JPEG oder PNG (sonst 422),
   4. prüft die Bildqualität mit `quality.check_quality()` (siehe unten). Zu kleine oder nicht lesbare Bilder: 422,
   5. speichert sie mit `storage.save_file()` unter `customer-images/<user_id>-<zufall>.<jpg|png>`,
   6. legt eine Zeile in `customer_images` mit Status `uploaded` und ggf. Warnungen in `quality_warning` an.
4. Der Router gibt das Bild als JSON zurück (201), inklusive Warnungen und `needs_upscale`. Das Original lädt das Frontend über `original_url`.

### Qualitätsprüfung (`app/images/quality.py`)

| Prüfung | Regel | Folge |
|---|---|---|
| Zielgröße | (Gravurbereich − 2 × 1 mm Rand) × 10 Pixel pro mm, z. B. 80 × 60 mm → 780 × 580 Pixel | – |
| Faktor ≤ 1 | Bild ist groß genug | ok |
| Faktor über 1 bis 4 | Bild ist kleiner, KI kann es hochskalieren | gespeichert, `needs_upscale: true` (US06 skaliert hoch) |
| Faktor über 4 | auch Hochskalieren reicht nicht | 422 „… mindestens 195 × 145 Pixel.“ |
| Kontrast | Standardabweichung der Grauwerte unter 25 | Warnung |
| Schärfe | Varianz des Laplace-Filters unter 30, gemessen bei Zielgröße | Warnung |

Faktor = um wie viel das Bild vergrößert werden müsste; die knappere Seite zählt. Handyfotos werden vorher laut EXIF gedreht.

## Oberfläche (Task 4): „Dein Bild hochladen“

- **Seite:** `frontend/bild-hochladen.html`. Sie ist von zwei Stellen aus erreichbar: dem ersten Knopf „Dein Bild hochladen“ auf der Startseite (`index.html`, Abschnitt „Über uns“) und dem Knopf „Bild hochladen“ auf der Produktseite bei Produkten mit eigenem Bild (Adresse `bild-hochladen.html?produkt=<id>`).
- **Ablauf auf der Seite** (`frontend/js/bild-hochladen.js`):
  1. Die Seite prüft die Anmeldung mit `requireLogin()` aus `auth-gate.js`. Ohne Anmeldung öffnet sich das Anmeldefenster, danach kommt der Kunde über `?weiter=` zurück auf die Seite. Die Bedienung bleibt ausgeblendet, bis jemand angemeldet ist.
  2. Angezeigt werden nur Produkte mit eigenem Bild, die nicht ausverkauft sind. Ein Produkt aus `?produkt=<id>` ist vorausgewählt. Gibt es nur ein Produkt, wird es gewählt. Jede Auswahl schreibt `?produkt=<id>` in die Adresse.
  3. Das Bild wird hineingezogen oder ausgewählt. Vorher prüft der Browser nur Typ (JPEG oder PNG) und Größe (höchstens 5 MB). Dann geht die Datei als `POST /api/images?product_id=<id>` über `requestJson()`. Während des Hochladens sind Auswahl und Ablagefläche gesperrt.
  4. Das Ergebnis zeigt das Bild (über `original_url`), Produktname und Basispreis, die Warnungen aus `quality_warnings` und bei `needs_upscale` den Hinweis auf das Hochskalieren. Der Knopf „Anderes Bild wählen“ setzt die Seite für ein neues Bild zurück.
- **Meldungen:** Antwort 401 öffnet das Anmeldefenster und zeigt den Hinweis zur Anmeldung. Alle anderen Fehler zeigen den Text des Servers (`ApiError.message`). Ist der Server nicht erreichbar, erscheint der Hinweis oben auf der Seite.
- **Zielgröße:** Unter der Ablagefläche steht die empfohlene Pixelgröße (z. B. 780 × 580 Pixel für 80 × 60 mm). Die Rechnung steht in `targetPixels()` und entspricht `quality.py`. Geprüft wird trotzdem nur im Backend.
- **Reine Hilfsfunktionen** in `frontend/js/modules/upload.js` (Adressen, Auswahl der Produkte, Zielgröße, Dateiprüfung), getestet in `frontend/tests/upload.test.js`.

**Bewusste Entscheidungen (Oberfläche):**
- **Vorprüfung im Browser nur für schnelle Meldungen:** Typ und Größe prüft der Browser vorab, damit der Kunde sofort etwas sieht. Die Regeln sind dieselben wie im Backend, das prüft aber immer noch alles.
- **Produkt in der Adresse statt im Browser-Speicher:** So bleibt die Auswahl beim Neuladen und beim Teilen des Links erhalten.

### Andockstellen für die Gestaltung

Aussehen und Anordnung (HTML, CSS) und Logik (JavaScript, KI) bearbeiten verschiedene Personen. Damit beides unabhängig geht, findet `js/bild-hochladen.js` seine Elemente nur über diese **IDs**. Die Elemente dürfen auf der Seite beliebig verschoben, verschachtelt und gestaltet werden (Klassen, CSS, Texte drumherum). **Nur die IDs müssen erhalten bleiben**, sonst funktioniert die Seite nicht mehr. Neue IDs für die Logik werden hier ergänzt.

| ID | Element | Was das JavaScript damit macht |
|---|---|---|
| `upload-access` | Hinweis (`<p>`) | zeigt „Bitte melde dich an …“ oder Serverfehler |
| `upload-panel` | Hauptbereich | wird bei fehlendem Zugriff ausgeblendet |
| `product-choices` | leerer Container | füllt ihn mit den Produktkarten (Buttons) |
| `no-products` | Hinweis | sichtbar, wenn es keine Produkte für eigene Bilder gibt |
| `size-hint` | Text | schreibt die ideale Pixelgröße des gewählten Produkts hinein |
| `upload-drop` | Ablagefläche (`<label>`) | Klick und Drag & Drop |
| `image-file` | `<input type="file">` | Dateiauswahl, muss in oder bei `upload-drop` liegen |
| `upload-status` | Text | „Bild wird geprüft …“ |
| `upload-error` | Hinweis | Fehlermeldungen |
| `upload-result` | Ergebnisbereich | wird nach erfolgreichem Upload sichtbar |
| `result-image` | `<img>` | hochgeladenes Bild |
| `result-product`, `result-price` | Text | Produktname, Basispreis |
| `result-success` | Hinweis | „Dein Bild eignet sich …“ bzw. „… beachte die Hinweise“ |
| `result-warnings` | `<ul>` | Hinweise zu Kontrast und Schärfe |
| `result-upscale` | Hinweis | „Dein Bild ist etwas klein …“ |
| `result-again` | Button | „Anderes Bild wählen“ |

Auf anderen Seiten gilt dasselbe Prinzip: Die Startseite füllt `home-products`, die Produktseite nutzt `add-to-cart` (führt bei Produkten mit eigenem Bild zur Upload-Seite), der Katalog `product-grid`. Die Adresse der Upload-Seite (`bild-hochladen.html?produkt=<id>`) baut `uploadPageUrl()` in `js/modules/upload.js`; Links von anderen Seiten sollten sie nutzen.

## Wichtige Dateien

| Datei | Aufgabe |
|---|---|
| `app/images/router.py` | Endpunkte, reicht nur an den Service weiter |
| `app/images/service.py` | Prüfung, Speichern, Rechteprüfung „nur eigene Bilder“, Fehlermeldungen |
| `app/images/quality.py` | Qualitätsprüfung (Auflösung, Kontrast, Schärfe), kennt weder Datenbank noch Speicher |
| `app/images/schemas.py` | Antwortformate `ImageResponse` und `UploadResponse` |
| `app/images/models.py` | Tabelle `customer_images` (gab es schon, unverändert) |
| `app/storage.py` | Bildspeicher (Neon Object Storage oder lokal `uploads/`) |
| `app/accounts/account_service.py` | `_anonymize` löscht Kundenbilder ohne Bestellung beim Konto-Löschen (US10), ebenfalls über `storage.delete_file` |
| `tests/test_images_service.py` | Tests für Prüfung und Service |
| `tests/test_images_router.py` | Tests der Endpunkte über HTTP |
| `tests/test_images_quality.py` | Tests der Qualitätsprüfung (Testbilder werden im Test erzeugt) |
| `frontend/bild-hochladen.html` | Seite „Dein Bild hochladen“ (Oberfläche, Task 4) |
| `frontend/js/bild-hochladen.js` | Seitenlogik: Produkte, Anmeldung, Upload, Ergebnis |
| `frontend/css/bild-hochladen.css` | Gestaltung der Seite (nur Variablen aus `design.css`) |
| `frontend/js/modules/upload.js` | Hilfsfunktionen ohne DOM: Adressen, Zielgröße, Dateiprüfung, Produktauswahl |
| `frontend/tests/upload.test.js` | Tests für `upload.js` (`node --test`) |

## Endpunkte

Alle nur für angemeldete Konten, sonst **401**.

| Methode | Pfad | Zweck | Fehlerfälle (Statuscode) |
|---|---|---|---|
| POST | `/api/images?product_id=<id>` | Bild hochladen (Bild als Body, kein Formular) | 404 Produkt fehlt/ausgeblendet oder ohne Gravurbereich, 422 Datei leer, über 5 MB, kein JPEG/PNG, nicht lesbar oder zu klein (Faktor über 4), 422 `product_id` fehlt |
| GET | `/api/images/{id}` | Daten zum eigenen Bild (JSON) | 404 Bild fehlt oder gehört jemand anderem |
| GET | `/api/images/{id}/original` | eigenes Originalbild als Datei | 404 Bild fehlt, gehört jemand anderem oder Datei fehlt im Speicher |

Antwort von GET `/api/images/{id}`:

```json
{"id": 1, "product_id": 3, "status": "uploaded", "created_at": "2026-11-24T10:00:00", "quality_warnings": [], "original_url": "/api/images/1/original"}
```

POST liefert dasselbe plus `"needs_upscale": true|false`.

Fehler bei der Datei (422) haben dasselbe Format wie die Formularfehler im Konto-Modul:

```json
{"detail": [{"loc": ["body", "image"], "msg": "Bitte wähle ein Bild im Format JPEG oder PNG."}]}
```

## Datenmodell

- **Datenbank:** Tabelle `customer_images`. Beim Upload werden `user_id`, `product_id`, `original_path` (der Schlüssel im Bildspeicher) und `status = "uploaded"` gesetzt. `quality_warning` enthält die Warnungen als Text, mehrere mit „; “ getrennt (leer, wenn alles passt). Die übrigen Spalten (`background_removed_path`, `processed_path`, `chosen_variant`, `was_upscaled`) bleiben leer, sie gehören zu US05 und US06.
- **Bildspeicher:** die Datei selbst unter `customer-images/<user_id>-<16 Hex-Zeichen>.<jpg|png>`.

## Bewusste Entscheidungen

- **Bild als Body statt Formular (multipart):** wie beim Profilbild (`PUT /api/account/avatar`). FastAPI braucht dafür kein Zusatzpaket (`python-multipart`).
- **Typ an den ersten Bytes erkennen („Magic Bytes“):** Dateiendung und `Content-Type` schickt der Browser mit, beides lässt sich fälschen.
- **Nur JPEG und PNG:** so steht es im Akzeptanzkriterium von US04. WebP ist beim Profilbild erlaubt, hier nicht.
- **Genau 5 MB sind erlaubt**, ab 5 MB + 1 Byte wird abgelehnt (`MAX_BYTES` in `service.py`). Die Grenze steht im Modul, nicht in `config.py`, damit für Task 1 und 2 keine gemeinsame Datei geändert werden musste.
- **Fremde Bilder geben 404 statt 403:** So erfährt niemand, ob es ein Bild mit dieser Nummer gibt.
- **Speicher-Schlüssel wird nicht ausgegeben:** Das Frontend bekommt nur `original_url`. So läuft jeder Abruf durch die Rechteprüfung.
- **Ausgeblendete Produkte gelten als nicht vorhanden** (404), passend zu `Product.is_hidden`.
- **Grenzwerte der Qualitätsprüfung** (mit Mario am 24.11.2026, aus dem KI-Plan vom 17.11.): 10 Pixel pro mm, 1 mm Rand, höchstens Faktor 4. Kontrast 25 statt der geplanten 30, weil gute Fotos im Test bei 31–32 lagen. Schärfe 30 statt 100, gemessen bei Zielgröße.
- **Schärfe bei Zielgröße messen:** Die Laplace-Varianz hängt stark von der Bildgröße ab (dasselbe scharfe Foto: 1132 bei 512 px, 10 bei 2048 px). Ohne Skalieren würde fast jedes Handyfoto als unscharf gewarnt. Nicht „vereinfachen“, ohne die Grenzwerte neu zu prüfen.
- **`needs_upscale` wird nicht gespeichert:** keine eigene Spalte, also keine Migration. US06 rechnet den Faktor aus Bild und Produkt selbst neu aus.
- **Produkt ohne Gravurbereich → 404** „Für dieses Produkt ist kein Bild-Upload möglich.“ Geprüft vor der Datei, weil es am Produkt liegt, nicht am Bild.
- **Zuerst alles prüfen, dann speichern:** Abgelehnte Bilder landen nie im Bildspeicher.

## Tests

- Ausführen: `python -m pytest tests/test_images_service.py tests/test_images_router.py tests/test_images_quality.py`
- Oberfläche: `cd frontend && node --test tests/upload.test.js`
- Abgedeckt:
  - **Normalfall:** PNG und JPEG hochladen, Eintrag mit Status `uploaded`, Datei im Speicher, eigenes Bild abrufen.
  - **Ungültige Eingaben:** leere Datei, PDF, WebP, GIF, SVG, abgeschnittener PNG-Anfang, fehlende `product_id`, unbekanntes oder ausgeblendetes Produkt. Ungültige Dateien werden nicht gespeichert.
  - **Grenzfälle:** genau 5 MB erlaubt, 5 MB + 1 Byte abgelehnt. Zwei Uploads bekommen verschiedene Schlüssel.
  - **Rechte:** ohne Anmeldung 401 auf allen Endpunkten, fremdes Bild 404, fehlende Datei im Speicher 404.
  - **Qualität:** Zielgröße 780 × 580, genau Faktor 4 erlaubt, 1 Pixel weniger abgelehnt (mit Mindestgröße in der Meldung), knappere Seite zählt, EXIF-Drehung, flaues/unscharfes/einfarbiges Bild (Warnungen), Schärfe unabhängig von der Bildgröße, transparentes PNG, kaputte Datei mit richtigem Anfang, „Dekompressionsbombe“, Produkt ohne Gravurbereich.

## Bekannte Grenzen

- **Kein Hochskalieren:** Bilder mit Faktor über 1 werden nur markiert. Hochskaliert wird erst in US06.
- **Grenzwerte nur mit Testbildern geprüft:** 5 Beispielfotos mit künstlicher Unschärfe. Mit echten Handyfotos nachjustieren (Konstanten oben in `quality.py`).
- **`product_type` wird nicht geprüft:** entscheidend ist nur, ob ein Gravurbereich eingetragen ist.
- **Kein Weg in den Warenkorb:** Die Seite endet nach der Prüfung. Der Hintergrund wird erst in US05 entfernt, das Aufbereiten und Hochskalieren kommt in US06, der Warenkorb mit Bildern in US07.
- **Browser-Vorprüfung ist nur eine Hilfe:** Sie prüft Typ und Größe, nicht die Bildqualität. Die Qualität wird nur im Backend geprüft.
- **Produkt-IDs:** Der Upload braucht ein Produkt mit Gravurbereich in der Datenbank (z. B. die „Gravurplatte (Demo)“ aus `python -m scripts.seed_db`). Die Upload-Seite holt die Produkte über die Katalog-API.
- **Alte Uploads werden nicht aufgeräumt:** Lädt ein Kunde mehrmals hoch, bleiben alle Bilder gespeichert.

## So erweiterst du das Modul

- **Neuen Dateityp zulassen:** in `detect_image_type()` die ersten Bytes des Formats ergänzen, `MSG_TYPE` anpassen, Test in `tests/test_images_service.py` (`test_png_and_jpeg_are_accepted`) ergänzen und den Fall aus `test_wrong_type_is_rejected` entfernen.
- **Größengrenze ändern:** `MAX_BYTES` in `app/images/service.py` ändern. Die Meldung `MSG_SIZE` und die Router-Vorabprüfung passen sich automatisch an.
- **Grenzwert ändern:** Konstante oben in `app/images/quality.py` (`PIXELS_PER_MM`, `MARGIN_MM`, `MAX_UPSCALE_FACTOR`, `MIN_CONTRAST`, `MIN_SHARPNESS`), dann `tests/test_images_quality.py` laufen lassen. Die Meldungen passen sich an.
- **Neue Warnung hinzufügen:** Messfunktion in `quality.py`, in `check_quality()` aufrufen und Text in `warnings` anhängen. Sie landet automatisch in `quality_warning` und in der API-Antwort.
