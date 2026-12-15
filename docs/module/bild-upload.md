# Bild-Upload

> Zuletzt aktualisiert: 01.12.2026 · US04 (Task 1 bis 4) und US05 (Hintergrund entfernen) · Marcus
> Vorlage nicht verändern – Kopie als `docs/module/<bereich>.md` anlegen. Abschnitte, die (noch) nicht zutreffen, mit „–“ füllen statt löschen.

## Zweck

Kunden laden ein eigenes Bild hoch, das auf ein Produkt graviert werden soll. Das Modul prüft die Datei (Typ und Größe) und die Bildqualität (Auflösung hart, Kontrast und Schärfe als Warnung), speichert das Original im Bildspeicher und legt dazu einen Eintrag in `customer_images` an. Danach entfernt eine lokale KI den Hintergrund (US05): der Kunde sieht das freigestellte Bild, kann auf das Original umschalten, und seine Wahl wird gespeichert. Jeder Kunde sieht nur seine eigenen Bilder.

## Zugehörige User Stories

| Story | Titel | Status |
|---|---|---|
| US04 | Bild hochladen und prüfen | in Arbeit (Task 1 Upload, Task 2 Dateiprüfung, Task 3 Bildqualität und Task 4 Oberfläche umgesetzt) |
| US05 | Hintergrund automatisch entfernen | in Arbeit (Modell, Freistellen, Umschalten, Vorschau, Auswahl per Klick und Pinsel, Vorschau auf Holz umgesetzt; Qualität mit echten Fotos noch offen) |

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

Danach, als eigener Aufruf, entfernt der Hintergrund (siehe „Hintergrund entfernen (US05)“ unten): `POST /api/images/{id}/remove-background`.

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
  4. Nach dem Upload ruft die Seite `POST /api/images/{id}/remove-background` auf. Währenddessen steht „Unsere KI entfernt den Hintergrund … (dauert ein paar Sekunden)“, die Ablagefläche ist gesperrt.
  5. Das Ergebnis zeigt die Vorschau (`js/modules/bild-vorschau.js`, siehe unten), Produktname und Basispreis, die Warnungen aus `quality_warnings` und bei `needs_upscale` den Hinweis auf das Hochskalieren. Ein Hinweis (kein Motiv, KI nicht verfügbar) steht darüber. Der Knopf „Anderes Bild wählen“ setzt die Seite für ein neues Bild zurück.
- **Meldungen:** Antwort 401 öffnet das Anmeldefenster und zeigt den Hinweis zur Anmeldung. Alle anderen Fehler zeigen den Text des Servers (`ApiError.message`). Ist der Server nicht erreichbar, erscheint der Hinweis oben auf der Seite.
- **Zielgröße:** Unter der Ablagefläche steht die empfohlene Pixelgröße (z. B. 780 × 580 Pixel für 80 × 60 mm). Die Rechnung steht in `targetPixels()` und entspricht `quality.py`. Geprüft wird trotzdem nur im Backend.
- **Reine Hilfsfunktionen** in `frontend/js/modules/upload.js` (Adressen, Auswahl der Produkte, Zielgröße, Dateiprüfung, Ereignis), getestet in `frontend/tests/upload.test.js`.
- **Vorschau** in `frontend/js/modules/bild-vorschau.js`: Umschalter „Freigestellt“, „Original“, „Auf Holz“ und „Auswählen“ (nur mit Freistellbild, siehe „Auswahl per Klick (SAM)“ und „Pinsel“). Freigestellt zeigt das PNG auf einem Schachbrett. „Auf Holz“ ist eine grobe Vorschau auf der Holzplatte (siehe „Vorschau auf Holz“) und speichert nichts. Ohne Freistellbild gibt es Original und „Auf Holz“. Klickt der Kunde auf „Freigestellt“ oder „Original“, speichert die Seite die Wahl über `PUT /api/images/{id}/variant`. Scheitert das Speichern, springt die Vorschau auf die vorige Wahl zurück.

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
| `bild-vorschau` | leerer Container (`<div>`) | Vorschau mit Umschaltern (`js/modules/bild-vorschau.js` füllt ihn) |
| `result-product`, `result-price` | Text | Produktname, Basispreis |
| `result-success` | Hinweis | „Dein Bild eignet sich …“ bzw. „… beachte die Hinweise“ |
| `result-warnings` | `<ul>` | Hinweise zu Kontrast und Schärfe |
| `result-upscale` | Hinweis | „Dein Bild ist etwas klein …“ |
| `result-again` | Button | „Anderes Bild wählen“ |

Der Hinweis zum Freistellen (`result-notice`) erzeugt `js/bild-hochladen.js` selbst direkt vor `result-success`. Er ist versteckt, bis es etwas zu sagen gibt.

**Hinweis für die Gestaltung:** Der Container `bild-vorschau` darf verschoben oder gestaltet werden, aber die Vorschau erzeugt darin ihre eigenen Elemente (Bilder, Umschalter). Stile dafür stehen in `css/bild-vorschau.css`.

Die Auswahl-Ansicht erzeugt `bild-vorschau.js` ebenfalls selbst. Die Klassen darin sind Teil der Logik und dürfen nur zusammen mit dem Skript geändert werden: `bild-vorschau-select` (klickbarer Bereich), `is-select-base` (Originalbild zum Antippen), `is-select-overlay` (Freigestelltes darüber), `bild-vorschau-marker` mit `is-keep` (grün) oder `is-remove` (rot), `bild-vorschau-controls` (Steuerleiste mit Werkzeug, Größe, Behalten/Entfernen, Rückgängig, Zurücksetzen), `bild-vorschau-hint` (Hinweistext) und `bild-vorschau-canvas` (Overlay für die Pinselstriche, mit `is-brush` am Auswahlbereich im Pinsel-Werkzeug). Die Holz-Ansicht nutzt `bild-vorschau-wood` (Holzplatte) und `bild-vorschau-note` (Hinweis darunter).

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
| `app/images/background.py` | Hintergrund entfernen (US05): KI-Modell u2net über rembg, Maske bereinigen, Motiv prüfen; kennt weder Datenbank noch Speicher |
| `frontend/bild-hochladen.html` | Seite „Dein Bild hochladen“ (Oberfläche, Task 4) |
| `frontend/js/bild-hochladen.js` | Seitenlogik: Produkte, Anmeldung, Upload, Freistellen, Ergebnis, Ereignis |
| `frontend/css/bild-hochladen.css` | Gestaltung der Seite (nur Variablen aus `design.css`) |
| `frontend/js/modules/bild-vorschau.js` | Vorschau mit Umschaltern (Freigestellt, Original, Auf Holz, Auswählen), Pinsel und Verlauf; reine Hilfsfunktionen für Tests |
| `frontend/js/modules/holz-vorschau.js` | Vorschau „Auf Holz“ im Browser: Holzbild, Gravur-Farbe, Einpassen |
| `frontend/css/bild-vorschau.css` | Gestaltung der Vorschau und der Auswahl (nur Variablen aus `design.css`, Brauntöne fest) |
| `app/images/selection.py` | Auswahl per Klick (US05): SAM über rembg, Embedding-Cache im Speicher, Kombination mit u2net; Pinselstriche (`stroke_mask`, `apply_strokes`); kennt weder Datenbank noch Speicher |
| `frontend/js/modules/upload.js` | Hilfsfunktionen ohne DOM: Adressen, Zielgröße, Dateiprüfung, Produktauswahl, Ereignis |
| `frontend/tests/upload.test.js` | Tests für `upload.js` (`node --test`) |
| `frontend/tests/bild-vorschau.test.js` | Tests für `bild-vorschau.js` (`node --test`) |
| `tests/test_images_background.py` | Tests für `background.py` mit Fake-Modell (optional mit echtem Modell) |
| `tests/test_images_selection.py` | Tests für `selection.py` und die Auswahl in `background.py` mit Fake-SAM (optional mit echtem SAM, `LASERFLOW_KI_TEST=1`) |

## Endpunkte

Alle nur für angemeldete Konten, sonst **401**.

| Methode | Pfad | Zweck | Fehlerfälle (Statuscode) |
|---|---|---|---|
| POST | `/api/images?product_id=<id>` | Bild hochladen (Bild als Body, kein Formular) | 404 Produkt fehlt/ausgeblendet oder ohne Gravurbereich, 422 Datei leer, über 5 MB, kein JPEG/PNG, nicht lesbar oder zu klein (Faktor über 4), 422 `product_id` fehlt |
| GET | `/api/images/{id}` | Daten zum eigenen Bild (JSON) | 404 Bild fehlt oder gehört jemand anderem |
| GET | `/api/images/{id}/original` | eigenes Originalbild als Datei | 404 Bild fehlt, gehört jemand anderem oder Datei fehlt im Speicher |
| POST | `/api/images/{id}/remove-background` | Hintergrund entfernen (US05) | 404 Bild fehlt oder fremd, 503 KI-Modell nicht verfügbar oder Fehler (Original bleibt gewählt) |
| GET | `/api/images/{id}/background-removed` | freigestelltes Bild als PNG | 404 kein Freistellbild, fremdes Bild oder Datei fehlt im Speicher |
| PUT | `/api/images/{id}/variant` | gewählte Variante speichern (`{"variant": "original" \| "background_removed"}`) | 404 Bild fehlt oder fremd, 409 kein Freistellbild, 422 unbekannte Variante |
| PUT | `/api/images/{id}/selection` | Auswahl per Klick und Pinsel (US05): alle Klicks in `points`, alle Striche in `strokes`, Freistellen mit Auswahl (Beispiel unten) | 404 Bild fehlt oder fremd, 422 mehr als 20 Klicks, mehr als 30 Striche, mehr als 500 Punkte je Strich, Koordinate außerhalb 0 bis 1, Pinselgröße außerhalb 0 bis 0,2, nach der Auswahl nichts übrig; 503 KI-Modell nicht verfügbar (Original bleibt gewählt) |

Antwort von GET `/api/images/{id}`:

```json
{"id": 1, "product_id": 3, "status": "uploaded", "created_at": "2026-11-24T10:00:00", "quality_warnings": [], "original_url": "/api/images/1/original"}
```

POST liefert dasselbe plus `"needs_upscale": true|false`.

Antwort von POST `/api/images/{id}/remove-background` (200): dasselbe wie GET, dazu `motif_found` und `message`. `background_removed_url` ist `null`, wenn es kein Freistellbild gibt:

```json
{"id": 1, "product_id": 3, "status": "ready", "chosen_variant": "background_removed", "background_removed_url": "/api/images/1/background-removed", "motif_found": true, "message": null, "quality_warnings": [], "original_url": "/api/images/1/original"}
```

Ohne eindeutiges Motiv: `motif_found: false`, `background_removed_url: null`, `chosen_variant: "original"` und `message` mit dem Hinweis „Wir konnten kein eindeutiges Motiv erkennen. Wir arbeiten mit deinem Originalbild weiter.“

Antwort von PUT `/api/images/{id}/selection` (200): gleiches Format wie bei `remove-background`. Bei einer Auswahl ist `message` immer `null`. Sind `points` und `strokes` beide leer, bedeutet das „Zurücksetzen“ und liefert die automatische Freistellung. Alte Anfragen nur mit `points` funktionieren weiter (`strokes` ist optional).

Beispiel Anfrage (ein Klick und ein Pinselstrich zum Entfernen):

```json
{
  "points": [{"x": 0.2, "y": 0.5, "keep": true}],
  "strokes": [{"points": [[0.6, 0.2], [0.7, 0.25], [0.8, 0.3]], "size": 0.05, "keep": false}]
}
```

`size` ist der Pinseldurchmesser relativ zur Bildbreite (Werkzeug-Größen S, M, L im Browser: 0,02, 0,05, 0,10). `keep` ist wie bei Klicks (Standard `true`).

Fehler bei der Datei (422) haben dasselbe Format wie die Formularfehler im Konto-Modul:

```json
{"detail": [{"loc": ["body", "image"], "msg": "Bitte wähle ein Bild im Format JPEG oder PNG."}]}
```

## Datenmodell

- **Datenbank:** Tabelle `customer_images`. Beim Upload werden `user_id`, `product_id`, `original_path` (der Schlüssel im Bildspeicher) und `status = "uploaded"` gesetzt. `quality_warning` enthält die Warnungen als Text, mehrere mit „; “ getrennt (leer, wenn alles passt).
- **Hintergrund (US05):** Nach dem Freistellen stehen `background_removed_path` (nur bei Motiv), `chosen_variant` (`original` oder `background_removed`) und `status = "ready"` drin. `chosen_variant` gilt für alle Stück des Bildes (US07 nutzt es). `processed_path` und `was_upscaled` bleiben leer, sie gehören zu US06. Es gibt keine Migration für US05, die Spalten existierten schon.
- **Bildspeicher:** die Datei selbst unter `customer-images/<user_id>-<16 Hex-Zeichen>.<jpg|png>`. Das Freistellbild liegt unter `customer-images/<user_id>-<16 Hex-Zeichen>-freigestellt.png`.

## Hintergrund entfernen (US05)

- **Ablauf** (`app/images/service.py`, `remove_background_for`): Original lesen → `background.remove_background()` → bei Motiv Freistellbild speichern, `background_removed_path` setzen, `chosen_variant = background_removed` → ohne Motiv bleibt das Original gewählt, der Hinweis kommt mit. Ein zweiter Aufruf ersetzt das Freistellbild und löscht die alte Datei erst nach dem Speichern in der Datenbank.
- **Modell:** `u2net` über das Paket `rembg` (`rembg[cpu]` in `requirements.txt`), läuft lokal auf dem Server. Es wird beim ersten Freistellen geladen (ca. 176 MB Download nach `~/.u2net`, nicht im Repo) und danach im Speicher gehalten. Der Import von `rembg` steht nur in `_get_session()`, damit App und Tests ohne Modell starten.
- **Schritte** (`background.py`): Bild laut EXIF drehen (wie bei der Qualitätsprüfung), Transparenz vom Modell holen, Alpha-Werte unter 20 auf 0 setzen, Anteil der deckenden Pixel (Alpha über 128) messen.
- **Schwellen:** Liegt der Anteil unter 2 % oder über 98 %, gibt es kein eindeutiges Motiv. Die Grenzen zählen mit (2 % und 98 % gelten noch als Motiv).
- **Messwerte aus der Planung** (Python 3.13, nicht erneut gemessen): Erster Aufruf mit Download etwa 3 s, danach Freistellen eines 1000 × 800 Pixel großen Bildes etwa 0,3 s. Das Ergebnis (`seconds`) wird gemessen und in `BackgroundResult` zurückgegeben.
- **Fallback:** Versagt das Modell (z. B. rembg fehlt oder Absturz), antwortet der Endpunkt mit 503 und der Hinweis „Die Bildaufbereitung ist gerade nicht verfügbar. Wir arbeiten mit deinem Originalbild weiter.“. Vorher speichert der Service `chosen_variant = original`.
- **Lokal statt externer Dienst:** Die Bilder gehen an keinen KI-Dienst im Internet (Akzeptanzkriterium 6).
- **Entfernte Bereiche werden nicht graviert:** Die Freistellung ist durchsichtig, die Gravur folgt nur dem sichtbaren Motiv.
- **Vorschau und Wahl:** Der Kunde kann jederzeit auf das Original umschalten. Das Original bleibt immer gespeichert.

### Pinsel (Erweiterung von US05)

- **Warum ein Pinsel:** Mario hat am 15.12. entschieden, dass der Kunde mit dem Pinsel markieren kann, statt mit Schieberegler oder Rahmen. Der Pinsel ist die genaueste Angabe des Kunden und hat das letzte Wort: Er wird nach u2net und SAM angewendet.
- **Reihenfolge:** u2net (Maske, gemerkt) → SAM-Klicks (`selection.apply_selection`) → Pinselstriche (`selection.apply_strokes`) → Alpha-Bereinigung. Ein Pinselstrich kann also auch Stellen zurückholen, die u2net oder SAM weggeschnitten haben.
- **Behalten:** Wo gemalt wurde, kommt die Farbe aus dem Originalbild und das Alpha wird 255. Die Farben kommen aus dem Original, weil u2net an weggeschnittenen Stellen keine verlässlichen Farben liefert.
- **Entfernen:** Alpha 0. Überlappen sich Striche, gewinnt der spätere. So lässt sich zu viel Entferntes mit „Behalten“ zurückmalen.
- **Form:** Eine Linie durch die Punkte des Strichs mit runden Enden (Kreis an jedem Punkt). Die Breite ist `size` mal Bildbreite, mindestens 1 Pixel (`selection.stroke_mask`).
- **Ausdünnung im Browser:** Beim Loslassen werden Punkte entfernt, die weniger als 0,4 % der Bildbreite vom vorigen liegen. Der letzte Punkt bleibt immer (`thinStroke` in `bild-vorschau.js`).
- **Verlauf:** „Rückgängig“ nimmt die letzte Aktion (Klick oder Strich) zurück und schickt die Auswahl neu. „Zurücksetzen“ löscht alles.
- **Grenzen:** höchstens 30 Striche (`MAX_STROKES`, muss im Browser gleich sein), höchstens 500 Punkte je Strich (`MAX_STROKE_POINTS`). Die Auswahl gilt, solange sie nicht zurückgesetzt wird; nach dem Neuladen ist sie weg wie bei Klicks.
- **Untere Grenze:** Gilt wie bei Klicks (0,2 %, `MIN_SELECTION_SHARE`). Nur Striche ohne Klicks sind möglich.

### Vorschau auf Holz (Erweiterung von US05)

- **Nur im Browser:** `renderWoodPreview` in `frontend/js/modules/holz-vorschau.js` legt das Motiv auf das Holzbild `img/vorschau/holz.webp` (1600 x 1120, Foto unserer echten Holzplatte, eigenes Foto des Teams; gerade geschnitten, Licht ausgeglichen, ins Querformat gedreht). Das Motiv hat 8 % Rand und wird mit „multiply“ über das Holz gelegt.
- **Gravur-Farbe:** `burnPixels` macht jeden Pixel dunkelbraun (60, 35, 18). Die Deckkraft ist Motiv-Alpha × (1 − Helligkeit): Schwarz wird voll deckend, Weiß bleibt Holz. Der Grund: Der Laser brennt dunkle Stellen stärker.
- **Keine Gravur-Aufbereitung:** Die echte Aufbereitung für den Laser (Produktionsdatei) ist US06 und ist hier nicht enthalten. Der Server rechnet nichts dafür.
- **Welche Variante:** Die gewählte Variante (Freigestellt oder Original). Die Ansicht speichert nichts.

### Auswahl per Klick (SAM, Erweiterung von US05)

- **Warum zwei Modelle:** u2net findet das vordere Hauptmotiv und trennt feine Kanten (Haare) gut, weiß aber nicht, welches Objekt der Kunde meint. SAM (Modell `sam`, vit_b, über rembg, ca. 360 MB Download nach `~/.u2net`) liefert zu einem Klick die Form genau dieses Objekts, an feinen Kanten aber nur grob.
- **Ablauf:** In der Vorschau wählt der Kunde „Auswählen“ und tippt auf Personen oder Dinge. Modus „Behalten“ (Standard) oder „Entfernen“. Jeder Tipp schickt alle bisherigen Punkte an `PUT /api/images/{id}/selection`. Der Server rechnet u2net neu, dann je Punkt eine SAM-Maske, und kombiniert beides (`selection.apply_selection`).
- **Kombinieren:** Die Behalten-Masken werden um 8 Pixel erweitert (`SELECTION_GROW_PX`), damit die Haarkanten von u2net nicht abgeschnitten werden. Die Entfernen-Masken nicht. Alpha = u2net-Alpha × Behalten-Maske, danach Entfernen-Masken auf 0, danach wie bisher `clean_alpha`.
- **Jeder Punkt einzeln:** Mehrere Personen in einem Aufruf liefern bei SAM nur ein Teilstück (im Test 3 %). Deshalb wird jeder Punkt für sich dekodiert.
- **Ein Tipp trifft manchmal nur ein Teil:** SAM liefert zu einem Punkt genau eine Form. Ein Tipp auf eine Brille ergibt oft nur die Brille, ein Tipp auf den Oberkörper meist die ganze Person. Deshalb sagt der Hinweis, bei fehlenden Teilen zusätzlich auf Oberkörper oder Haare zu tippen; die Masken werden vereint.
- **Embedding gemerkt:** Der Encoder braucht auf der CPU etwa 3,4 s pro Bild, der Decoder für einen Klick nur etwa 0,1 s (Messwerte bei 1600 × 900 Pixel). Das Ergebnis des Encoders (ca. 4 MB) liegt im Arbeitsspeicher, höchstens `MAX_CACHED` = 8 Bilder, das älteste fliegt raus. Schlüssel ist der Speicherpfad des Originals, jeder Upload hat einen eigenen. Der Cache geht bei einem Neustart verloren, der erste Klick danach kostet wieder etwa 3,4 s.
- **Zurücksetzen:** Eine leere Punktliste ergibt wieder die automatische Freistellung von oben.
- **Untere Grenze:** Bleibt nach der Auswahl weniger als 0,2 % übrig (`MIN_SELECTION_SHARE` in `background.py`), antwortet der Endpunkt mit 422 „Mit dieser Auswahl bleibt nichts zum Gravieren übrig.“ und speichert nichts. Sie ist bewusst kleiner als die 2 % der Automatik, weil der Kunde auch kleine Dinge wählen darf (z. B. nur ein Gesicht). Die obere Grenze (98 %) gilt bei der Auswahl nicht, weil der Kunde bewusst gewählt hat.
- **Zurückholen, was u2net entfernt hat:** Liegt die SAM-Form eines Behalten-Klicks zu weniger als 25 % im u2net-Motiv (`RECOVER_MAX_OVERLAP` in `selection.py`), hat u2net das Objekt als Hintergrund entfernt, z. B. eine Person neben einer Sehenswürdigkeit oder die Sehenswürdigkeit selbst. Dann wird die SAM-Form deckend übernommen. Ihre Kanten sind gröber als die von u2net, dafür kann der Kunde alles zurückholen.
- **Die Auswahl wird nicht gespeichert:** Der Server kennt nur das Ergebnis (Freistellbild). Nach dem Neuladen sind Klicks und Striche weg, das gespeicherte Freistellbild bleibt.
- **Messwerte mit einem Testfoto** (mehrere Personen, auf 1600 Pixel verkleinert, CPU): automatische Freistellung 70,5 % deckend; ein Klick auf eine Person 21 % bzw. 9 %; zwei Klicks auf zwei Personen 30 %; „Entfernen“ an einer Stelle 61 %. Das sind Stichproben mit einem Testfoto, keine Prüfung mit echten Kundenfotos.

### Tempo (US05, Erweiterung)

- **Arbeitsgröße:** Freigestellt wird mit 1200 px an der längsten Seite (`DEFAULT_WORK_PX`). Große Gravurbereiche bekommen mehr: `work_px_for()` nimmt die größere Seite des Gravurbereichs in Pixeln (z. B. 1580 px bei 160 × 120 mm), höchstens `MAX_WORK_PX` = 2000 px. Den Wert ermittelt `_work_px()` im Service aus dem Produkt des Bildes. Gemessen laut Planung: PNG bei 2000 px 5,6 MB und 1,6 s Kodierung, bei 1200 px 1,8 MB und 0,7 s.
- **Zwischenspeicher:** Vier Speicher, je LRU, jeweils nur für die letzten Bilder: das Original direkt nach dem Upload (`_original_cache`, 8 Bilder), das Freistellbild (`_cutout_cache`, `CUTOUT_CACHE_SIZE` = 8), die u2net-Maske (`background._mask_cache`, `MASK_CACHE_SIZE` = 8) und das SAM-Embedding (`selection._cache`, `MAX_CACHED` = 8). Die Maske hängt nur vom Bild ab, nicht von den Klicks: Ein Klick braucht deshalb nur den SAM-Decoder (ca. 0,1 s) statt u2net neu. Die automatische Freistellung rechnet u2net immer neu und merkt das Ergebnis danach für die Klicks.
- **Schlüssel:** Speicherpfad des Originals plus Arbeitsgröße (`<pfad>@<work_px>`). Ein Embedding oder eine Maske passt nur zu genau der Größe, mit der sie berechnet wurde.
- **Löschfrist:** `purge_expired_images` entfernt die Einträge eines gelöschten Bildes aus allen Zwischenspeichern (`background.forget`), danach liegt nichts mehr davon im Arbeitsspeicher.
- **Vorwärmen:** Beim Upload startet einmal pro Serverprozess ein Hintergrund-Thread, der u2net und SAM lädt (`_start_warm_up`, `background.warm_up`). Der Upload wartet nicht darauf. Fehlt rembg, steht nur ein Hinweis im Terminal, der Upload läuft weiter.
- **Stoppuhr im Terminal:** Pro Freistellung eine Zeile im Logger `uvicorn.error.laserflow` (erscheint ohne Änderung an `main.py`). Format: `Freistellen 1200x800 px: vorbereiten 0.02 s, u2net 1.30 s, Auswahl 0.00 s, PNG 0.70 s (1.8 MB), gesamt 2.02 s`. Bei einer Maske aus dem Speicher steht `u2net 0.00 s (gemerkt)`. Die Zahlen oben zeigen nur das Format, sie sind keine Messung. `seconds` im Ergebnis umfasst Vorbereiten bis PNG-Kodierung.

### Ereignis `laserflow:image-ready` (für den Warenkorb, US07)

Die Seite meldet über `document` ein Ereignis, sobald ein Bild für den Warenkorb bereit ist: nach dem Freistellen (auch bei fehlendem Motiv oder nach dem Fallback auf das Original), nach jedem gespeicherten Variantenwechsel und nach jeder Auswahl per Klick (auch nach „Zurücksetzen“). Bei einem Netzfehler, bei dem nicht klar ist, was der Server gespeichert hat, kommt keines.

Felder im `event.detail`:

| Feld | Inhalt |
|---|---|
| `imageId` | ID des Bildes in `customer_images` |
| `productId` | ID des Produkts |
| `variant` | `"background_removed"` oder `"original"` (gewählte Variante) |
| `priceCent` | Basispreis des Produkts in Cent |

Beispiel:

```js
document.addEventListener("laserflow:image-ready", (event) => {
  const { imageId, productId, variant, priceCent } = event.detail;
  // z. B. Knopf „In den Warenkorb“ freischalten
});
```

Name der Konstante: `IMAGE_READY_EVENT` in `js/modules/upload.js`. Die Felder baut `imageReadyDetail()` dort.

## Löschfrist (Datenschutz)

- **Regel:** Kundenbilder, die älter als `IMAGE_RETENTION_DAYS` = 7 Tage sind und weder im Warenkorb (`cart_items`) noch in einer Bestellung (`order_items`) stecken, werden gelöscht (`service.purge_expired_images`).
- **Was passiert:** Alle Dateien im Bildspeicher werden gelöscht (Original, Freistellbild, Gravurbild). Der Eintrag in `customer_images` bleibt mit `status = "deleted"` (Löschen nur per Flag), Freistell- und Gravurpfad werden geleert. Für den Kunden verhält sich ein gelöschtes Bild wie ein unbekanntes (404).
- **Wann:** bei jedem Upload, vor dem Speichern des neuen Bildes. So braucht es keinen eigenen Zeitplaner und keine Änderung an `app/main.py`. Scheitert das Aufräumen, wird es protokolliert, der Upload geht trotzdem durch.
- **Warum:** Kundenfotos zeigen oft Personen und liegen im gemeinsamen Bildspeicher. Sie sollen nicht länger als nötig gespeichert bleiben (Datensparsamkeit, DSGVO).
- **Hinweis für den Kunden:** Auf der Upload-Seite unter der Ablagefläche (`size-hint`): „Dein Bild wird nach 7 Tagen gelöscht, wenn es nicht im Warenkorb oder in einer Bestellung ist.“ Der Text steht als `RETENTION_NOTE` in `frontend/js/bild-hochladen.js` und muss zur Konstante im Service passen.

## Bewusste Entscheidungen

- **Bild als Body statt Formular (multipart):** wie beim Profilbild (`PUT /api/account/avatar`). FastAPI braucht dafür kein Zusatzpaket (`python-multipart`).
- **Typ an den ersten Bytes erkennen („Magic Bytes“):** Dateiendung und `Content-Type` schickt der Browser mit, beides lässt sich fälschen.
- **Nur JPEG und PNG:** so steht es im Akzeptanzkriterium von US04. WebP ist beim Profilbild erlaubt, hier nicht.
- **Freistellbilder als PNG statt WebP (US05):** PNG ist verlustfrei, die Kanten bleiben scharf. Bei einer Gravur wären Kompressionsartefakte an den Kanten sichtbar. WebP wäre kleiner, ist für die Gravur aber nicht geprüft.
- **Genau 5 MB sind erlaubt**, ab 5 MB + 1 Byte wird abgelehnt (`MAX_BYTES` in `service.py`). Die Grenze steht im Modul, nicht in `config.py`, damit für Task 1 und 2 keine gemeinsame Datei geändert werden musste.
- **Fremde Bilder geben 404 statt 403:** So erfährt niemand, ob es ein Bild mit dieser Nummer gibt.
- **Speicher-Schlüssel wird nicht ausgegeben:** Das Frontend bekommt nur `original_url`. So läuft jeder Abruf durch die Rechteprüfung.
- **Ausgeblendete Produkte gelten als nicht vorhanden** (404), passend zu `Product.is_hidden`.
- **Auswahl als ganze Liste:** Jeder Aufruf schickt alle Klicks und alle Striche. So bleibt der Server ohne gespeicherte Auswahl, und eine Auswahl lässt sich durch „Rückgängig“ oder „Zurücksetzen“ zurücknehmen.
- **Grenzwerte der Qualitätsprüfung** (mit Mario am 24.11.2026, aus dem KI-Plan vom 17.11.): 10 Pixel pro mm, 1 mm Rand, höchstens Faktor 4. Kontrast 25 statt der geplanten 30, weil gute Fotos im Test bei 31–32 lagen. Schärfe 30 statt 100, gemessen bei Zielgröße.
- **Schärfe bei Zielgröße messen:** Die Laplace-Varianz hängt stark von der Bildgröße ab (dasselbe scharfe Foto: 1132 bei 512 px, 10 bei 2048 px). Ohne Skalieren würde fast jedes Handyfoto als unscharf gewarnt. Nicht „vereinfachen“, ohne die Grenzwerte neu zu prüfen.
- **`needs_upscale` wird nicht gespeichert:** keine eigene Spalte, also keine Migration. US06 rechnet den Faktor aus Bild und Produkt selbst neu aus.
- **Produkt ohne Gravurbereich → 404** „Für dieses Produkt ist kein Bild-Upload möglich.“ Geprüft vor der Datei, weil es am Produkt liegt, nicht am Bild.
- **Zuerst alles prüfen, dann speichern:** Abgelehnte Bilder landen nie im Bildspeicher.
- **Upload-Endpunkt läuft im Threadpool** (`run_in_threadpool`): Prüfung und Speichern blockieren den Server nicht. Das Freistellen ist ein eigener Aufruf, damit der Upload schnell bleibt.

## Tests

- Ausführen: `python -m pytest tests/test_images_service.py tests/test_images_router.py tests/test_images_quality.py tests/test_images_background.py tests/test_images_selection.py`
- Oberfläche: `cd frontend && node --test tests/upload.test.js tests/bild-vorschau.test.js`
- Hintergrund (US05): Ohne Modell laufen alle Tests mit einem Fake (`background._run_model` ersetzt). Der Test mit dem echten Modell läuft nur mit installiertem rembg und `LASERFLOW_KI_TEST=1`.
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
- **Kein Warenkorb auf der Seite:** Die Seite endet nach der Vorschau und meldet das Ereignis `laserflow:image-ready`. Den Knopf „In den Warenkorb“ baut US07. Das Hochskalieren kommt in US06.
- **Freistellen ist ungeprüft mit echten Fotos:** Die Tests nutzen ein Fake-Modell. Ob das Modell mit echten Handyfotos (Haare, Glas, helle Hintergründe) gut freistellt, ist von Hand zu prüfen. Die Schwellen 2 % und 98 % sind nur Startwerte.
- **Erstes Freistellen dauert länger:** Das Modell (ca. 176 MB) lädt beim ersten Mal herunter. Die Rechenzeit wächst mit der Bildgröße. Das Akzeptanzkriterium „höchstens 10 s“ ist mit echten Bildern noch nicht nachgewiesen.
- **Zwei gleichzeitige erste Freistellungen** warten auf das Laden des Modells (eine Sperre verhindert das doppelte Laden des Modells).
- **Auswahl nur per Maus oder Finger:** Die Auswahl-Fläche reagiert auf Mausklicks und Fingertipps. Eine Bedienung nur mit der Tastatur ist noch nicht möglich. Die Umschalter selbst sind Buttons.
- **Zwischenspeicher nur im Arbeitsspeicher jedes Serverprozesses:** Bei mehreren Prozessen hat jeder einen eigenen Cache, nach einem Neustart ist er leer und das Original wird einmal aus Neon geladen. Das Freistellergebnis wird weiterhin bei jedem Klick nach Neon geschrieben. Speichern erst beim Warenkorb wäre schneller, ändert aber den Ablauf mit US07 und ist offen.
- **Große Handyfotos werden verkleinert:** Freigestellt wird mit 1200 px an der längsten Seite, bei großen Gravurbereichen bis höchstens `MAX_WORK_PX` = 2000 px (`app/images/background.py`); das Original bleibt unverändert gespeichert. Die Gravur braucht nur (Gravurbereich − 2 mm) × 10 px/mm. Grund: Ein Freistellbild in voller Handy-Auflösung war rund 8 MB groß und musste bei jedem Klick über das Netz zu Neon und zurück in den Browser, das dauerte über den Hotspot 30–60 s. Dazu merkt sich der Service die zuletzt gelesenen Originale (`ORIGINAL_CACHE_SIZE` = 8), und der Browser darf das Original eine Stunde behalten (`Cache-Control`). Gemessen im Sandkasten (CPU, Foto 3664 × 2062): erster Klick auf ein neues Bild etwa 8,5 s (Embedding), jeder weitere etwa 1 s plus Übertragung von rund 2,8 MB. Die SAM-Maske wird in Encoder-Größe berechnet und erst dann mit Pillow vergrößert, weil `transform_masks` aus rembg dafür mehrere GB Speicher brauchte.
- **Teilweise entfernte Objekte:** Hat u2net ein Objekt nur zum Teil entfernt (mehr als 25 % der SAM-Form sind noch im Motiv), gilt weiter die u2net-Kante. Der fehlende Teil kommt dann nicht zurück, außer der Kunde malt ihn mit dem Pinsel an.
- **Pinsel-Kanten sind hart:** Striche haben keine weichen Übergänge. Eine weiche Kante ist nicht umgesetzt.
- **Holz-Vorschau ist eine Annäherung:** Das Holz ist ein Foto unserer echten Platte, die Brennfarbe ist aber geschätzt. Die Helligkeit folgt einer Faustregel (`burnPixels`), keine Messung der Brenntiefe.
- **Erster Klick mit Modell-Download:** SAM lädt beim allerersten Klick nach (ca. 360 MB, einmalig).
- **Qualität ungeprüft mit echten Fotos:** Im Testfoto fehlte bei einem Klick auf eine Frau ein Teil des Haars oben. Die Form ist brauchbar, aber nicht perfekt, und sie ist von Hand zu prüfen.
- **Bilder liegen lokal:** Freistellbilder liegen wie Originale in `uploads/` bzw. im Bildspeicher, siehe „Offen“ in `CLAUDE.md`.
- **Browser-Vorprüfung ist nur eine Hilfe:** Sie prüft Typ und Größe, nicht die Bildqualität. Die Qualität wird nur im Backend geprüft.
- **Produkt-IDs:** Der Upload braucht ein Produkt mit Gravurbereich in der Datenbank (z. B. die „Gravurplatte (Demo)“ aus `python -m scripts.seed_db`). Die Upload-Seite holt die Produkte über die Katalog-API.
- **Löschfrist läuft nur beim Upload:** Abgelaufene Bilder werden beim nächsten Upload irgendeines Kunden gelöscht, nicht zu einer festen Uhrzeit. Lädt eine Woche lang niemand hoch, bleiben sie so lange liegen.
- **Bestellte Bilder bleiben vorerst dauerhaft:** Das Löschen nach der fertigen Produktion fehlt noch (gehört zum Modul production).
- **Modell muss auf dem Server installiert sein:** Ohne rembg (`pip install -r requirements.txt`) antwortet das Freistellen mit 503. Der Kunde kann trotzdem mit dem Original weiterarbeiten.

## So erweiterst du das Modul

- **Neuen Dateityp zulassen:** in `detect_image_type()` die ersten Bytes des Formats ergänzen, `MSG_TYPE` anpassen, Test in `tests/test_images_service.py` (`test_png_and_jpeg_are_accepted`) ergänzen und den Fall aus `test_wrong_type_is_rejected` entfernen.
- **Größengrenze ändern:** `MAX_BYTES` in `app/images/service.py` ändern. Die Meldung `MSG_SIZE` und die Router-Vorabprüfung passen sich automatisch an.
- **Grenzwert ändern:** Konstante oben in `app/images/quality.py` (`PIXELS_PER_MM`, `MARGIN_MM`, `MAX_UPSCALE_FACTOR`, `MIN_CONTRAST`, `MIN_SHARPNESS`), dann `tests/test_images_quality.py` laufen lassen. Die Meldungen passen sich an.
- **Freistellen anpassen:** `ALPHA_CUTOFF`, `MIN_MOTIF_SHARE`, `MAX_MOTIF_SHARE` oben in `app/images/background.py`, dann `tests/test_images_background.py` laufen lassen. Das Modell wechseln: `MODEL_NAME` (rembg kennt weitere Modelle).
- **Auswahl anpassen:** `SELECTION_GROW_PX`, `MAX_POINTS` (muss in `bild-vorschau.js` als `MAX_POINTS` gleich sein), `MAX_STROKES` und `MAX_STROKE_POINTS` (ebenso in `bild-vorschau.js`), `MAX_CACHED` und `SAM_MODEL` oben in `app/images/selection.py`, dann `tests/test_images_selection.py` laufen lassen.
- **Tempo anpassen:** `DEFAULT_WORK_PX` und `MAX_WORK_PX` oben in `app/images/background.py`, Zwischenspeicher-Größen (`MASK_CACHE_SIZE`, `CUTOUT_CACHE_SIZE`, `ORIGINAL_CACHE_SIZE`) in `background.py` bzw. `service.py`. Tests: `tests/test_images_background.py` und `tests/test_images_service.py` laufen lassen.
- **Neue Warnung hinzufügen:** Messfunktion in `quality.py`, in `check_quality()` aufrufen und Text in `warnings` anhängen. Sie landet automatisch in `quality_warning` und in der API-Antwort.
