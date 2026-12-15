"""Tests für die Endpunkte unter /api/images (US04) über HTTP.

Eigene kleine App mit /api/auth (zum Anmelden) und /api/images, Datenbank im
Arbeitsspeicher, Bilder im Test-Ordner. Aufbau wie in test_account_router.py.
"""

import io
import re

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("httpx", reason="Für die Endpunkt-Tests: pip install httpx")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app import config  # noqa: E402
from app.accounts import service as accounts_service  # noqa: E402
from app.accounts.router import router as auth_router  # noqa: E402
from app.catalog.models import Product  # noqa: E402
from app.database import get_db, init_db  # noqa: E402
from app.images import background, selection, service  # noqa: E402
from app.images.router import router as images_router  # noqa: E402

PASSWORD = "geheim123"
def image_bytes(width: int = 780, height: int = 580, fmt: str = "PNG", flat: bool = False) -> bytes:
    """Echtes Testbild (Schachbrett, scharf und kontrastreich). ``flat`` = einfarbig grau."""
    if flat:
        image = Image.new("L", (width, height), 128)
    else:
        y, x = np.indices((height, width))
        image = Image.fromarray((((x // 40 + y // 40) % 2) * 255).astype(np.uint8))
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


PNG = image_bytes()


def register_body(email: str) -> dict:
    return {
        "email": email,
        "password": PASSWORD,
        "first_name": "Anna",
        "last_name": "Muster",
        "street": "Musterstraße",
        "house_number": "12",
        "postal_code": "12345",
        "city": "Musterstadt",
    }


@pytest.fixture
def sent_mails(monkeypatch):
    mails = []
    monkeypatch.setattr(accounts_service, "send_mail", lambda to, subject, body: mails.append(body))
    return mails


@pytest.fixture
def setup(sent_mails, tmp_path, monkeypatch):
    """App, Datenbank (StaticPool, damit alle Sessions dieselbe sehen) und ein Produkt."""
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    init_db(bind=engine)
    testing_session = sessionmaker(bind=engine, autoflush=False)

    with testing_session() as db:
        product = Product(
            name="Gravurplatte", width_mm=100, height_mm=80, price_cent=2990,
            engraving_width_mm=80, engraving_height_mm=60,
        )
        db.add(product)
        db.commit()
        product_id = product.id

    def override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(images_router)
    app.dependency_overrides[get_db] = override_get_db
    yield app, product_id
    engine.dispose()


def login_as(app, sent_mails, email: str) -> TestClient:
    """Neuer Client, registriert und bestätigt (danach angemeldet)."""
    client = TestClient(app)
    client.post("/api/auth/register", json=register_body(email))
    code = re.search(r"Bestätigungscode lautet: (\d{4})", sent_mails[-1]).group(1)
    client.post("/api/auth/verify", json={"email": email, "code": code})
    return client


@pytest.fixture
def anna(setup, sent_mails):
    app, _ = setup
    return login_as(app, sent_mails, "anna@example.de")


@pytest.fixture
def product_id(setup):
    return setup[1]


def upload(client, product_id, content=PNG):
    return client.post(f"/api/images?product_id={product_id}", content=content, headers={"Content-Type": "image/png"})


# --------------------------------------------------------------------------- Anmeldung


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/api/images?product_id=1"),
        ("get", "/api/images/1"),
        ("get", "/api/images/1/original"),
        ("post", "/api/images/1/remove-background"),
        ("get", "/api/images/1/background-removed"),
        ("put", "/api/images/1/variant"),
        ("put", "/api/images/1/selection"),
    ],
)
def test_without_login_gives_401(setup, method, path):
    app, _ = setup
    assert getattr(TestClient(app), method)(path).status_code == 401


# --------------------------------------------------------------------------- Normalfall


def test_upload_and_fetch_own_image(anna, product_id):
    response = upload(anna, product_id)
    assert response.status_code == 201
    data = response.json()
    assert data["product_id"] == product_id
    assert data["status"] == "uploaded"
    assert data["original_url"] == f"/api/images/{data['id']}/original"
    assert "original_path" not in data  # Speicher-Schlüssel bleibt intern
    assert data["quality_warnings"] == []
    assert data["needs_upscale"] is False
    assert "quality_warning" not in data  # interner Text, nach außen nur die Liste

    assert anna.get(f"/api/images/{data['id']}").json()["id"] == data["id"]
    original = anna.get(data["original_url"])
    assert original.status_code == 200
    assert original.content == PNG
    assert original.headers["content-type"] == "image/png"


# --------------------------------------------------------------------------- ungültige Eingaben


def test_wrong_type_gives_422_with_message(anna, product_id):
    response = upload(anna, product_id, content=b"%PDF-1.4 ...")
    assert response.status_code == 422
    assert response.json()["detail"] == [{"loc": ["body", "image"], "msg": service.MSG_TYPE}]


def test_empty_file_gives_422(anna, product_id):
    response = upload(anna, product_id, content=b"")
    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"] == service.MSG_EMPTY


def test_too_large_file_gives_422(anna, product_id):
    content = PNG + b"\x00" * service.MAX_BYTES
    response = upload(anna, product_id, content=content)
    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"] == service.MSG_SIZE


def test_unknown_product_gives_404(anna):
    response = upload(anna, 999)
    assert response.status_code == 404
    assert response.json()["detail"] == service.MSG_PRODUCT_NOT_FOUND


def test_missing_product_id_gives_422(anna):
    response = anna.post("/api/images", content=PNG)
    assert response.status_code == 422


# --------------------------------------------------------------------------- nur eigene Bilder


def test_foreign_image_gives_404(setup, sent_mails, anna, product_id):
    app, _ = setup
    image_id = upload(anna, product_id).json()["id"]
    ben = login_as(app, sent_mails, "ben@example.de")

    assert ben.get(f"/api/images/{image_id}").status_code == 404
    assert ben.get(f"/api/images/{image_id}/original").status_code == 404


# --------------------------------------------------------------------------- Qualitätsprüfung (Task 3)


def test_too_small_image_gives_422_with_minimum_size(anna, product_id):
    response = upload(anna, product_id, content=image_bytes(150, 100))
    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"] == (
        "Das Bild ist zu klein für dieses Produkt. Es braucht mindestens 195 × 145 Pixel."
    )


def test_small_image_is_accepted_and_needs_upscale(anna, product_id):
    response = upload(anna, product_id, content=image_bytes(390, 290))
    assert response.status_code == 201
    assert response.json()["needs_upscale"] is True


def test_warnings_in_upload_and_get(anna, product_id):
    data = upload(anna, product_id, content=image_bytes(flat=True)).json()
    assert len(data["quality_warnings"]) == 2
    assert anna.get(f"/api/images/{data['id']}").json()["quality_warnings"] == data["quality_warnings"]


def test_product_without_engraving_area_gives_404(setup, anna):
    app, _ = setup
    db = next(app.dependency_overrides[get_db]())
    plain = Product(name="Fertiges Brett", width_mm=300, height_mm=200, price_cent=1990)
    db.add(plain)
    db.commit()
    response = upload(anna, plain.id)
    assert response.status_code == 404
    assert response.json()["detail"] == "Für dieses Produkt ist kein Bild-Upload möglich."


# --------------------------------------------------------------------------- Hintergrund entfernen (US05)


def fake_model(share: float):
    """Ersetzt das KI-Modell: Motiv deckt die oberen ``share`` Anteile ab, der Rest ist transparent."""
    def run(content: bytes):
        width, height = Image.open(io.BytesIO(content)).size
        alpha = np.zeros(width * height, dtype=np.uint8)
        alpha[: round(share * width * height)] = 255
        rgba = np.zeros((height, width, 4), dtype=np.uint8)
        rgba[..., 3] = alpha.reshape(height, width)
        return Image.fromarray(rgba, mode="RGBA")

    return run


@pytest.fixture(autouse=True)
def no_warm_up_and_empty_caches(monkeypatch):
    """Kein Vorwärmen im Hintergrund in Tests, und jeder Test startet mit leeren Zwischenspeichern."""
    monkeypatch.setattr(service, "WARM_UP_ENABLED", False)
    service.clear_caches()
    yield
    service.clear_caches()


@pytest.fixture
def model(monkeypatch):
    """Standard: Motiv mit 50 % Anteil. Tests setzen mit monkeypatch eigene Fakes."""
    monkeypatch.setattr(background, "_run_model", fake_model(0.5))


def remove_background(client, image_id):
    return client.post(f"/api/images/{image_id}/remove-background")


def test_remove_background_with_motif(anna, product_id, model):
    image_id = upload(anna, product_id).json()["id"]
    response = remove_background(anna, image_id)

    assert response.status_code == 200
    data = response.json()
    assert data["motif_found"] is True
    assert data["message"] is None
    assert data["chosen_variant"] == "background_removed"
    assert data["background_removed_url"] == f"/api/images/{image_id}/background-removed"
    assert data["original_url"] == f"/api/images/{image_id}/original"
    assert "background_removed_path" not in data  # Speicher-Schlüssel bleibt intern
    assert data["status"] == "ready"


def test_background_removed_is_png_and_original_stays(anna, product_id, model):
    image_id = upload(anna, product_id).json()["id"]
    remove_background(anna, image_id)

    cut_out = anna.get(f"/api/images/{image_id}/background-removed")
    assert cut_out.status_code == 200
    assert cut_out.headers["content-type"] == "image/png"
    assert cut_out.content.startswith(b"\x89PNG")
    assert anna.get(f"/api/images/{image_id}/original").content == PNG


def test_remove_background_without_motif_gives_200_with_message(anna, product_id, monkeypatch):
    monkeypatch.setattr(background, "_run_model", fake_model(0.0))
    image_id = upload(anna, product_id).json()["id"]
    data = remove_background(anna, image_id).json()

    assert data["motif_found"] is False
    assert data["message"] == service.MSG_NO_MOTIF
    assert data["background_removed_url"] is None
    assert data["chosen_variant"] == "original"
    assert anna.get(f"/api/images/{image_id}/background-removed").status_code == 404


def test_model_error_gives_503_and_original_stays_chosen(anna, product_id, monkeypatch):
    def broken(content):
        raise RuntimeError("Modell kaputt")

    monkeypatch.setattr(background, "_run_model", broken)
    image_id = upload(anna, product_id).json()["id"]

    response = remove_background(anna, image_id)
    assert response.status_code == 503
    assert response.json()["detail"] == service.MSG_BACKGROUND_UNAVAILABLE
    assert anna.get(f"/api/images/{image_id}").json()["chosen_variant"] == "original"


def test_remove_background_for_foreign_or_unknown_image_gives_404(setup, sent_mails, anna, product_id, model):
    app, _ = setup
    image_id = upload(anna, product_id).json()["id"]
    ben = login_as(app, sent_mails, "ben@example.de")

    assert remove_background(ben, image_id).status_code == 404
    assert remove_background(anna, 999).status_code == 404
    assert ben.get(f"/api/images/{image_id}/background-removed").status_code == 404


def test_background_removed_without_path_gives_404(anna, product_id):
    image_id = upload(anna, product_id).json()["id"]
    assert anna.get(f"/api/images/{image_id}/background-removed").status_code == 404


def test_put_variant_original_and_background_removed(anna, product_id, model):
    image_id = upload(anna, product_id).json()["id"]
    remove_background(anna, image_id)

    chosen = anna.put(f"/api/images/{image_id}/variant", json={"variant": "original"})
    assert chosen.status_code == 200
    assert chosen.json()["chosen_variant"] == "original"

    chosen = anna.put(f"/api/images/{image_id}/variant", json={"variant": "background_removed"})
    assert chosen.status_code == 200
    assert chosen.json()["chosen_variant"] == "background_removed"
    assert anna.get(f"/api/images/{image_id}").json()["chosen_variant"] == "background_removed"


def test_put_unknown_variant_gives_422(anna, product_id):
    image_id = upload(anna, product_id).json()["id"]
    response = anna.put(f"/api/images/{image_id}/variant", json={"variant": "processed"})
    assert response.status_code == 422
    assert response.json()["detail"] == [{"loc": ["body", "variant"], "msg": service.MSG_VARIANT}]


def test_put_background_removed_without_cutout_gives_409(anna, product_id):
    image_id = upload(anna, product_id).json()["id"]
    response = anna.put(f"/api/images/{image_id}/variant", json={"variant": "background_removed"})
    assert response.status_code == 409
    assert response.json()["detail"] == service.MSG_NO_BACKGROUND_REMOVED


def test_put_variant_foreign_image_gives_404(setup, sent_mails, anna, product_id):
    app, _ = setup
    image_id = upload(anna, product_id).json()["id"]
    ben = login_as(app, sent_mails, "ben@example.de")
    assert ben.put(f"/api/images/{image_id}/variant", json={"variant": "original"}).status_code == 404


def test_second_remove_background_replaces_cutout(anna, product_id, model, tmp_path):
    image_id = upload(anna, product_id).json()["id"]
    first = remove_background(anna, image_id).json()["background_removed_url"]
    second = remove_background(anna, image_id).json()["background_removed_url"]
    assert first == second  # gleiche Adresse, die Datei dahinter ist neu
    assert anna.get(second).status_code == 200


# --------------------------------------------------------------------------- Auswahl per Klick (US05, Erweiterung)


@pytest.fixture
def fake_sam(monkeypatch):
    """SAM-Ersatz: Der Klick markiert die Bildhälfte, auf der er liegt (kein echtes Modell)."""

    def encode(img):
        height, width = np.asarray(img).shape[:2]
        return selection.Encoding(embedding=np.zeros((1, 1, 1, 1), np.float32), transform=np.eye(3), size=(height, width))

    def decode(encoding, x_px, y_px):
        height, width = encoding.size
        mask = np.zeros((height, width), dtype=bool)
        if x_px < width / 2:
            mask[:, : width // 2] = True
        else:
            mask[:, width // 2 :] = True
        return mask

    monkeypatch.setattr(selection, "_encode", encode)
    monkeypatch.setattr(selection, "_decode", decode)
    selection._cache.clear()


def select(client, image_id, points):
    return client.put(f"/api/images/{image_id}/selection", json={"points": points})


LEFT = {"x": 0.2, "y": 0.5, "keep": True}


def test_selection_gives_cutout_and_response(anna, product_id, model, fake_sam):
    image_id = upload(anna, product_id).json()["id"]
    response = select(anna, image_id, [LEFT])

    assert response.status_code == 200
    data = response.json()
    assert data["motif_found"] is True
    assert data["message"] is None
    assert data["chosen_variant"] == "background_removed"
    assert data["background_removed_url"] == f"/api/images/{image_id}/background-removed"
    assert "background_removed_path" not in data
    assert anna.get(data["background_removed_url"]).headers["content-type"] == "image/png"


def test_selection_without_keep_flag_means_keep(anna, product_id, model, fake_sam):
    image_id = upload(anna, product_id).json()["id"]
    response = select(anna, image_id, [{"x": 0.2, "y": 0.5}])
    assert response.status_code == 200


def test_empty_points_give_automatic_cutout(anna, product_id, model, fake_sam):
    image_id = upload(anna, product_id).json()["id"]
    response = select(anna, image_id, [])
    assert response.status_code == 200
    assert response.json()["motif_found"] is True


def test_selection_that_leaves_nothing_gives_422(anna, product_id, monkeypatch, fake_sam):
    monkeypatch.setattr(background, "_run_model", fake_model(0.0))
    image_id = upload(anna, product_id).json()["id"]
    # Dieselbe Hälfte behalten und entfernen: es bleibt nichts übrig
    response = select(anna, image_id, [LEFT, {"x": 0.2, "y": 0.5, "keep": False}])

    assert response.status_code == 422
    assert response.json()["detail"] == [{"loc": ["body", "points"], "msg": service.MSG_EMPTY_SELECTION}]


@pytest.mark.parametrize(
    "points",
    [
        [{"x": 1.5, "y": 0.5}],  # über den Rand
        [{"x": 0.5, "y": -0.1}],  # unter Null
        [{"x": 0.5}],  # y fehlt
    ],
)
def test_invalid_coordinates_give_422(anna, product_id, model, fake_sam, points):
    image_id = upload(anna, product_id).json()["id"]
    assert select(anna, image_id, points).status_code == 422


def test_more_than_20_points_give_422(anna, product_id, model, fake_sam):
    image_id = upload(anna, product_id).json()["id"]
    response = select(anna, image_id, [LEFT] * (selection.MAX_POINTS + 1))
    assert response.status_code == 422


def test_selection_for_foreign_or_unknown_image_gives_404(setup, sent_mails, anna, product_id, model, fake_sam):
    app, _ = setup
    image_id = upload(anna, product_id).json()["id"]
    ben = login_as(app, sent_mails, "ben@example.de")

    assert select(ben, image_id, [LEFT]).status_code == 404
    assert select(anna, 999, [LEFT]).status_code == 404


def test_selection_model_error_gives_503_and_original_chosen(anna, product_id, monkeypatch, fake_sam):
    def broken(*args):
        raise RuntimeError("SAM kaputt")

    monkeypatch.setattr(selection, "_decode", broken)
    image_id = upload(anna, product_id).json()["id"]

    response = select(anna, image_id, [LEFT])
    assert response.status_code == 503
    assert response.json()["detail"] == service.MSG_BACKGROUND_UNAVAILABLE
    assert anna.get(f"/api/images/{image_id}").json()["chosen_variant"] == "original"


def test_original_may_be_cached_by_the_browser(anna, product_id):
    """Das Original ändert sich nie; der Browser muss es bei jedem Klick der Auswahl nicht neu laden."""
    image_id = upload(anna, product_id).json()["id"]

    response = anna.get(f"/api/images/{image_id}/original")

    assert response.headers["cache-control"] == "private, max-age=3600"


# --------------------------------------------------------------------------- Pinsel (US05, Erweiterung)


def stroke_body(points=None, size=0.05, keep=True):
    return {"points": points if points is not None else [[0.2, 0.5], [0.4, 0.5]], "size": size, "keep": keep}


def select_with_strokes(client, image_id, strokes, points=None):
    body = {"points": points or [], "strokes": strokes}
    return client.put(f"/api/images/{image_id}/selection", json=body)


def test_stroke_only_selection_gives_200(anna, product_id, model, fake_sam):
    image_id = upload(anna, product_id).json()["id"]
    response = select_with_strokes(anna, image_id, [stroke_body()])

    assert response.status_code == 200
    data = response.json()
    assert data["motif_found"] is True
    assert data["chosen_variant"] == "background_removed"


def test_stroke_with_keep_false_and_no_keep_flag(anna, product_id, model, fake_sam):
    image_id = upload(anna, product_id).json()["id"]
    body = {"points": [], "strokes": [{"points": [[0.5, 0.5]], "size": 0.02}]}
    assert anna.put(f"/api/images/{image_id}/selection", json=body).status_code == 200


def test_clicks_and_strokes_together_give_200(anna, product_id, model, fake_sam):
    image_id = upload(anna, product_id).json()["id"]
    response = select_with_strokes(anna, image_id, [stroke_body(keep=False)], points=[LEFT])
    assert response.status_code == 200


def test_stroke_with_500_points_is_allowed(anna, product_id, model, fake_sam):
    image_id = upload(anna, product_id).json()["id"]
    points = [[0.2, round(i / 500, 4)] for i in range(500)]
    assert select_with_strokes(anna, image_id, [stroke_body(points=points)]).status_code == 200


def test_empty_strokes_and_points_give_automatic_cutout(anna, product_id, model, fake_sam):
    image_id = upload(anna, product_id).json()["id"]
    response = select_with_strokes(anna, image_id, [])
    assert response.status_code == 200
    assert response.json()["motif_found"] is True


@pytest.mark.parametrize(
    "strokes",
    [
        [stroke_body()] * (selection.MAX_STROKES + 1),  # 31 Striche
        [stroke_body(points=[[0.2, 0.5]] * 501)],  # 501 Punkte in einem Strich
        [stroke_body(points=[])],  # Strich ohne Punkte
        [stroke_body(points=[[1.5, 0.5], [0.2, 0.5]])],  # x über dem Rand
        [stroke_body(points=[[0.2, -0.1]])],  # y unter Null
        [stroke_body(size=0)],  # Pinsel ohne Dicke
        [stroke_body(size=0.3)],  # Pinsel über 0,2
        [{"points": [[0.2, 0.5]]}],  # Dicke fehlt
    ],
)
def test_invalid_strokes_give_422(anna, product_id, model, fake_sam, strokes):
    image_id = upload(anna, product_id).json()["id"]
    assert select_with_strokes(anna, image_id, strokes).status_code == 422


def test_old_body_with_points_only_still_works(anna, product_id, model, fake_sam):
    image_id = upload(anna, product_id).json()["id"]
    assert anna.put(f"/api/images/{image_id}/selection", json={"points": [LEFT]}).status_code == 200
