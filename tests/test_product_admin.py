"""Tests für "Produkte verwalten" (US14): admin_service.py und admin_router.py.

Akzeptanzkriterien:
    1. Beim Hinzufügen: Name, Produktbilder, Beschreibung, Maße, Preis, Produktart.
    2. Mit Kundenbild: CAD-Vorlage, Gravurbereich, Lasereinstellungen. Fertig: Laserprogramm.
       Material wird nicht erfasst.
    3. Bearbeiten und als ausverkauft markieren.
    4. Nie löschen, nur ausblenden (und wieder einblenden); bleibt für die Bestellhistorie.
    5. Nur Mitarbeiter und Admins.
"""

import base64
import io

import pytest
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import config, storage
from app.accounts.models import User
from app.accounts.service import hash_password
from app.catalog import admin_service, service
from app.catalog.admin_service import Upload
from app.catalog.models import Product
from app.catalog.schemas import ProductResponse
from app.database import init_db

PASSWORD = "geheim123"


def png_bytes(color=(200, 150, 100)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30), color).save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch):
    """Dateien landen im lokalen Testordner, nie im Bildspeicher."""
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(config, "STORAGE_BUCKET", "")
    return tmp_path


@pytest.fixture
def session_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    init_db(bind=engine)
    yield sessionmaker(bind=engine, autoflush=False)
    engine.dispose()


@pytest.fixture
def db(session_factory):
    session = session_factory()
    yield session
    session.close()


def board_data(**changes) -> dict:
    data = {
        "name": "Holzbrett mit deinem Foto", "description": "Dein Foto, graviert in Birke. 6 mm stark.",
        "width_mm": "200", "height_mm": "160", "depth_mm": "6", "price_cent": "2990",
        "product_type": "customer_image", "engraving_width_mm": "180", "engraving_height_mm": "140",
        "laser_settings": "Leistung 40 %, Geschwindigkeit 300 mm/s, 2 Durchgänge",
    }
    data.update(changes)
    return data


def finished_data(**changes) -> dict:
    data = {
        "name": "Telefonzelle", "description": "Modell zum Zusammenstecken.", "width_mm": "100",
        "height_mm": "200", "depth_mm": "", "price_cent": "1490", "product_type": "finished",
    }
    data.update(changes)
    return data


def image():
    return Upload("foto.png", png_bytes())


def cad():
    return Upload("vorlage.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>")


def program():
    return Upload("telefonzelle.lbrn2", b"<LightBurnProject/>")


def errors_of(call):
    with pytest.raises(admin_service.ProductValidationError) as error:
        call()
    return error.value.fields


# --------------------------------------------------------------------------- Kriterium 1 + 2: Anlegen


def test_create_customer_image_product(db):
    product = admin_service.create_product_with_files(db, board_data(), images=[image(), image()], cad=cad())
    assert (product.name, product.price_cent, product.width_mm, product.depth_mm) == (
        "Holzbrett mit deinem Foto", 2990, 200, 6)
    assert (product.engraving_width_mm, product.engraving_height_mm) == (180, 140)
    assert product.laser_settings.startswith("Leistung 40 %")
    assert product.cad_template_path.startswith(f"products/{product.id}/cad-vorlage-")
    assert storage.read_file(product.cad_template_path).startswith(b"<svg")
    assert product.laser_program_path is None
    assert [img.sort_order for img in product.images] == [0, 1]
    assert not product.is_hidden and not product.is_sold_out
    assert product in service.list_visible_products(db)  # sofort im Katalog


def test_create_finished_product(db):
    product = admin_service.create_product_with_files(db, finished_data(), images=[image()], program=program())
    assert product.laser_program_path.endswith(".lbrn2")
    assert (product.cad_template_path, product.engraving_width_mm, product.laser_settings, product.depth_mm) == (
        None, None, None, None)


def test_missing_fields_are_reported_together(db):
    fields = errors_of(lambda: admin_service.create_product_with_files(
        db, board_data(name="", description="", width_mm="0", price_cent="", engraving_width_mm="",
                       laser_settings=""), images=[]))
    assert set(fields) == {"name", "description", "width_mm", "price_cent", "engraving_width_mm",
                           "laser_settings", "cad_template", "images"}
    assert db.query(Product).count() == 0


def test_type_specific_requirements(db):
    assert errors_of(lambda: admin_service.create_product_with_files(db, finished_data(), images=[image()]))[
        "laser_program"] == admin_service.MSG_PROGRAM_MISSING
    assert errors_of(lambda: admin_service.create_product_with_files(db, board_data(product_type="holz"), images=[image()]))[
        "product_type"] == admin_service.MSG_TYPE
    too_big = errors_of(lambda: admin_service.create_product_with_files(
        db, board_data(engraving_width_mm="250"), images=[image()], cad=cad()))
    assert too_big["engraving_width_mm"] == admin_service.MSG_ENGRAVING_TOO_BIG


@pytest.mark.parametrize(("upload", "field", "message"), [
    (Upload("vorlage.pdf", b"x"), "cad_template", admin_service.MSG_CAD_TYPE),
    (Upload("vorlage.svg", b""), "cad_template", admin_service.MSG_FILE_EMPTY),
    (Upload("vorlage.svg", b"x" * (admin_service.MAX_FILE_BYTES + 1)), "cad_template", admin_service.MSG_FILE_TOO_BIG),
])
def test_cad_file_checks(db, upload, field, message):
    assert errors_of(lambda: admin_service.create_product_with_files(db, board_data(), images=[image()], cad=upload))[
        field] == message


@pytest.mark.parametrize(("upload", "message"), [
    (Upload("bild.gif", b"GIF89a"), admin_service.MSG_IMAGE_TYPE),
    (Upload("bild.svg", b"<svg/>"), admin_service.MSG_IMAGE_TYPE),  # kein SVG als Produktbild
    (Upload("bild.png", b"kein Bild"), admin_service.MSG_IMAGE_BROKEN),
])
def test_image_checks(db, upload, message):
    assert errors_of(lambda: admin_service.create_product_with_files(db, board_data(), images=[upload], cad=cad()))[
        "images"] == message


def test_too_many_images(db):
    images = [image() for _ in range(admin_service.MAX_IMAGES + 1)]
    assert errors_of(lambda: admin_service.create_product_with_files(db, board_data(), images=images, cad=cad()))[
        "images"] == admin_service.MSG_IMAGES_TOO_MANY


def test_uploaded_images_get_an_api_url(db):
    product = admin_service.create_product_with_files(db, board_data(), images=[image()], cad=cad())
    response = ProductResponse.from_product(product)
    assert response.images == [f"/api/products/images/{product.images[0].id}"]
    content, content_type = admin_service.image_file(db, product.images[0].id)
    assert content.startswith(b"\x89PNG") and content_type == "image/png"


def test_demo_images_keep_their_path(db):
    product = service.create_product(db, name="Alt", description="Alt.", width_mm=10, height_mm=10, depth_mm=None,
                                     price_cent=100, product_type="finished", image_paths=["img/produkte/alt.webp"])
    assert ProductResponse.from_product(product).images == ["img/produkte/alt.webp"]
    with pytest.raises(admin_service.ProductFileNotFoundError):
        admin_service.image_file(db, product.images[0].id)


# --------------------------------------------------------------------------- Kriterium 3: Bearbeiten


def test_update_keeps_files_when_none_are_sent(db):
    product = admin_service.create_product_with_files(db, board_data(), images=[image()], cad=cad())
    old_cad = product.cad_template_path
    updated = admin_service.update_product(db, product.id, board_data(name="Neuer Name", price_cent="3490"))
    assert (updated.name, updated.price_cent, updated.cad_template_path, len(updated.images)) == (
        "Neuer Name", 3490, old_cad, 1)


def test_update_replaces_cad_and_adds_or_removes_images(db):
    product = admin_service.create_product_with_files(db, board_data(), images=[image(), image()], cad=cad())
    first, second = product.images
    first_key, old_cad = first.file_path, product.cad_template_path
    updated = admin_service.update_product(db, product.id, board_data(), images=[image()],
                                           cad=Upload("neu.dxf", b"0\nSECTION"), remove_image_ids={first.id})
    assert updated.cad_template_path.endswith(".dxf") and updated.cad_template_path != old_cad
    assert storage.read_file(old_cad) is not None  # alte Vorlage bleibt im Speicher
    assert storage.read_file(first_key) is None  # entferntes Bild ist weg
    assert [img.sort_order for img in updated.images] == [0, 1]
    assert updated.images[0].id == second.id


def test_last_image_cannot_be_removed(db):
    product = admin_service.create_product_with_files(db, board_data(), images=[image()], cad=cad())
    fields = errors_of(lambda: admin_service.update_product(db, product.id, board_data(),
                                                            remove_image_ids={product.images[0].id}))
    assert fields["images"] == admin_service.MSG_IMAGES_MISSING


def test_switching_type_needs_the_other_file(db):
    product = admin_service.create_product_with_files(db, board_data(), images=[image()], cad=cad())
    fields = errors_of(lambda: admin_service.update_product(db, product.id, finished_data()))
    assert fields["laser_program"] == admin_service.MSG_PROGRAM_MISSING
    updated = admin_service.update_product(db, product.id, finished_data(), program=program())
    assert (updated.product_type, updated.cad_template_path, updated.engraving_width_mm, updated.laser_settings) == (
        "finished", None, None, None)
    assert updated.laser_program_path is not None


def test_update_unknown_product(db):
    with pytest.raises(service.ProductNotFoundError):
        admin_service.update_product(db, 999, board_data())


def test_sold_out_still_works(db):
    product = admin_service.create_product_with_files(db, board_data(), images=[image()], cad=cad())
    assert service.set_sold_out(db, product.id, True).is_sold_out


# --------------------------------------------------------------------------- Kriterium 4: nie löschen


def test_hide_and_show_again(db):
    product = admin_service.create_product_with_files(db, board_data(), images=[image()], cad=cad())
    service.set_hidden(db, product.id, True)
    assert product not in service.list_visible_products(db)
    assert db.get(Product, product.id) is not None  # bleibt in der Datenbank
    service.set_hidden(db, product.id, False)
    assert product in service.list_visible_products(db)


def test_there_is_no_delete_function():
    assert not any("delete" in name for name in dir(admin_service) if not name.startswith("_"))


# --------------------------------------------------------------------------- HTTP, Kriterium 5


httpx = pytest.importorskip("httpx", reason="Für die Endpunkt-Tests: pip install httpx")


@pytest.fixture
def client(session_factory):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.accounts.router import router as accounts_router
    from app.catalog.admin_router import router as admin_router
    from app.catalog.router import router as catalog_router
    from app.database import get_db

    session = session_factory()
    for email, role in (("mia@example.de", "employee"), ("ada@example.de", "admin"), ("anna@example.de", "customer")):
        session.add(User(email=email, password_hash=hash_password(PASSWORD), role=role, first_name="X",
                         last_name="Y", is_verified=True, is_active=True))
    session.commit()
    session.close()

    def override_get_db():
        db_session = session_factory()
        try:
            yield db_session
        finally:
            db_session.close()

    app = FastAPI()
    app.include_router(accounts_router)
    app.include_router(admin_router)
    app.include_router(catalog_router)
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client


def login(client, email):
    assert client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200


def b64(content: bytes) -> str:
    return base64.b64encode(content).decode()


def board_json(**changes) -> dict:
    """Wie das Frontend es schickt: Textfelder plus Dateien als Base64."""
    return {**board_data(**changes),
            "images": [{"name": "foto.png", "data": b64(png_bytes())}],
            "cad_template": {"name": "vorlage.svg", "data": b64(b"<svg xmlns='http://www.w3.org/2000/svg'/>")}}


def test_create_needs_employee(client):
    assert client.post("/api/products", json=board_json()).status_code == 401
    login(client, "anna@example.de")
    assert client.post("/api/products", json=board_json()).status_code == 403


@pytest.mark.parametrize("email", ["mia@example.de", "ada@example.de"])
def test_create_edit_and_download(client, email):
    login(client, email)
    created = client.post("/api/products", json=board_json())
    assert created.status_code == 201
    body = created.json()
    product_id = body["id"]
    assert body["cad_template"] == "SVG"
    assert body["images"][0].startswith("/api/products/images/")

    catalog = client.get("/api/products").json()
    assert [item["name"] for item in catalog] == ["Holzbrett mit deinem Foto"]
    assert "laser_settings" not in catalog[0] and "cad_template" not in catalog[0]  # intern bleibt intern
    assert client.get(body["images"][0]).status_code == 200

    detail = client.get(f"/api/products/manage/{product_id}").json()
    assert detail["laser_settings"].startswith("Leistung")
    cad_file = client.get(detail["cad_template_url"])
    assert cad_file.status_code == 200 and "attachment" in cad_file.headers["content-disposition"]

    changed = client.put(f"/api/products/{product_id}", json=board_data(price_cent="3990"))
    assert changed.status_code == 200 and changed.json()["price_cent"] == 3990


def test_validation_errors_come_as_fields(client):
    login(client, "mia@example.de")
    response = client.post("/api/products", json=board_json(name=""))
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["message"] == admin_service.MSG_CHECK_FIELDS
    assert detail["fields"] == {"name": admin_service.MSG_NAME}


def test_internal_endpoints_need_employee(client):
    login(client, "mia@example.de")
    product_id = client.post("/api/products", json=board_json()).json()["id"]
    client.post("/api/auth/logout")
    login(client, "anna@example.de")
    assert client.get(f"/api/products/manage/{product_id}").status_code == 403
    assert client.get(f"/api/products/{product_id}/cad-template").status_code == 403
    assert client.put(f"/api/products/{product_id}", json=board_data()).status_code == 403


def test_broken_base64_is_a_field_error(client):
    login(client, "mia@example.de")
    data = board_json()
    data["images"] = [{"name": "foto.png", "data": "kein base64!!"}]
    response = client.post("/api/products", json=data)
    assert response.status_code == 422
    assert "images" in response.json()["detail"]["fields"]


def test_remove_image_ids_over_http(client):
    login(client, "mia@example.de")
    data = board_json()
    data["images"].append({"name": "zwei.png", "data": b64(png_bytes((10, 20, 30)))})
    created = client.post("/api/products", json=data).json()
    first_id = created["image_items"][0]["id"]
    changed = client.put(f"/api/products/{created['id']}", json={**board_data(), "remove_image_ids": [first_id]})
    assert changed.status_code == 200
    assert [item["id"] for item in changed.json()["image_items"]] == [created["image_items"][1]["id"]]

