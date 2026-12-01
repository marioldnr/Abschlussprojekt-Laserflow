"""Tests für app/orders/cart_service.py (US07 Task 1): Warenkorb im Kundenkonto.

Datenbank im Arbeitsspeicher (Fixture ``db`` aus conftest.py).
"""

import pytest

from app.accounts.models import User
from app.catalog.models import Product, ProductImage
from app.images.models import CustomerImage
from app.orders import cart_service
from app.orders.models import CartItem


@pytest.fixture
def user(db):
    account = User(email="anna@example.de", password_hash="x", is_verified=True)
    db.add(account)
    db.commit()
    return account


@pytest.fixture
def other_user(db):
    account = User(email="ben@example.de", password_hash="x", is_verified=True)
    db.add(account)
    db.commit()
    return account


def make_product(db, name="X-Wing", price_cent=2490, **extra):
    product = Product(name=name, width_mm=200, height_mm=150, price_cent=price_cent, product_type="finished", **extra)
    db.add(product)
    db.commit()
    return product


@pytest.fixture
def product(db):
    return make_product(db)


@pytest.fixture
def plate(db):
    """Produkt mit eigenem Bild (wie die Demo-Gravurplatte)."""
    item = make_product(db, name="Gravurplatte", price_cent=1290, engraving_width_mm=80, engraving_height_mm=60)
    item.product_type = "customer_image"
    db.commit()
    return item


def make_image(db, owner, product, status="uploaded"):
    image = CustomerImage(user_id=owner.id, product_id=product.id, original_path=f"customer-images/{owner.id}-x.png", status=status)
    db.add(image)
    db.commit()
    return image


# --------------------------------------------------------------------------- Normalfall


def test_empty_cart(db, user):
    cart = cart_service.get_cart(db, user)
    assert cart.items == []
    assert cart.item_count == 0
    assert cart.total_cent == 0


def test_add_and_show_with_totals(db, user, product):
    second = make_product(db, name="Telefonzelle", price_cent=1000)
    second.images.append(ProductImage(file_path="img/produkte/telefonzelle-1.jpg", sort_order=0))
    db.commit()

    cart_service.add_item(db, user, product.id, 2)
    cart_service.add_item(db, user, second.id, 1)
    cart = cart_service.get_cart(db, user)

    assert [line.name for line in cart.items] == ["X-Wing", "Telefonzelle"]
    assert cart.items[0].line_total_cent == 4980
    assert cart.items[0].image is None
    assert cart.items[1].image == "img/produkte/telefonzelle-1.jpg"
    assert cart.item_count == 3
    assert cart.total_cent == 5980


def test_same_product_twice_increases_quantity(db, user, product):
    cart_service.add_item(db, user, product.id, 2)
    cart_service.add_item(db, user, product.id, 3)
    assert db.query(CartItem).count() == 1
    assert cart_service.get_cart(db, user).items[0].quantity == 5


def test_quantity_never_above_20(db, user, product):
    cart_service.add_item(db, user, product.id, 15)
    cart_service.add_item(db, user, product.id, 10)
    assert cart_service.get_cart(db, user).items[0].quantity == 20


def test_set_quantity_and_remove(db, user, product):
    item = cart_service.add_item(db, user, product.id, 1)
    cart_service.set_quantity(db, user, item.id, 7)
    assert cart_service.get_cart(db, user).items[0].quantity == 7
    cart_service.remove_item(db, user, item.id)
    assert cart_service.get_cart(db, user).items == []


def test_cart_stays_after_new_session(db, user, product):
    """Der Warenkorb hängt am Konto, nicht an der Sitzung: neu laden liefert dasselbe."""
    cart_service.add_item(db, user, product.id, 4)
    db.expire_all()
    assert cart_service.get_cart(db, user).items[0].quantity == 4


# --------------------------------------------------------------------------- ungültige Eingaben


def test_unknown_product(db, user):
    with pytest.raises(cart_service.ProductNotFoundError):
        cart_service.add_item(db, user, 999)


def test_hidden_product(db, user):
    hidden = make_product(db, is_hidden=True)
    with pytest.raises(cart_service.ProductNotFoundError):
        cart_service.add_item(db, user, hidden.id)


def test_sold_out_product(db, user):
    sold_out = make_product(db, is_sold_out=True)
    with pytest.raises(cart_service.SoldOutError) as error:
        cart_service.add_item(db, user, sold_out.id)
    assert error.value.status_code == 409


def test_product_with_customer_image_needs_image(db, user, plate):
    with pytest.raises(cart_service.NeedsImageError):
        cart_service.add_item(db, user, plate.id)
    assert db.query(CartItem).count() == 0


# --------------------------------------------------------------------------- nur eigener Warenkorb


def test_customers_only_see_their_own_cart(db, user, other_user, product):
    cart_service.add_item(db, user, product.id, 2)
    assert cart_service.get_cart(db, other_user).items == []


def test_foreign_item_cannot_be_changed_or_removed(db, user, other_user, product):
    item = cart_service.add_item(db, user, product.id, 2)
    with pytest.raises(cart_service.ItemNotFoundError):
        cart_service.set_quantity(db, other_user, item.id, 5)
    with pytest.raises(cart_service.ItemNotFoundError):
        cart_service.remove_item(db, other_user, item.id)
    assert cart_service.get_cart(db, user).items[0].quantity == 2


def test_unknown_item(db, user):
    with pytest.raises(cart_service.ItemNotFoundError):
        cart_service.set_quantity(db, user, 12345, 1)


# --------------------------------------------------------------------------- Produkt ändert sich später


def test_item_becomes_unavailable_but_stays_visible(db, user, product):
    cart_service.add_item(db, user, product.id, 1)
    product.is_sold_out = True
    db.commit()
    line = cart_service.get_cart(db, user).items[0]
    assert line.is_available is False


def test_price_change_is_reflected_in_cart(db, user, product):
    """Im Warenkorb gilt der aktuelle Preis; erst die Bestellung (Task 5) hält ihn fest."""
    cart_service.add_item(db, user, product.id, 2)
    product.price_cent = 3000
    db.commit()
    assert cart_service.get_cart(db, user).total_cent == 6000


# --------------------------------------------------------------------------- Produkt mit eigenem Bild (Task 3)


def test_product_with_own_image_goes_into_cart(db, user, plate):
    image = make_image(db, user, plate)
    cart_service.add_item(db, user, plate.id, 1, image.id)
    line = cart_service.get_cart(db, user).items[0]
    assert line.customer_image_id == image.id
    assert line.image == f"/api/images/{image.id}/original"  # Kundenbild statt Produktfoto
    assert line.price_cent == 1290


def test_same_image_twice_increases_quantity(db, user, plate):
    image = make_image(db, user, plate)
    cart_service.add_item(db, user, plate.id, 1, image.id)
    cart_service.add_item(db, user, plate.id, 2, image.id)
    assert db.query(CartItem).count() == 1
    assert cart_service.get_cart(db, user).items[0].quantity == 3


def test_different_images_are_separate_lines(db, user, plate):
    first = make_image(db, user, plate)
    second = make_image(db, user, plate)
    cart_service.add_item(db, user, plate.id, 1, first.id)
    cart_service.add_item(db, user, plate.id, 1, second.id)
    assert [line.customer_image_id for line in cart_service.get_cart(db, user).items] == [first.id, second.id]


def test_foreign_image_is_rejected(db, user, other_user, plate):
    foreign = make_image(db, other_user, plate)
    with pytest.raises(cart_service.ImageNotUsableError):
        cart_service.add_item(db, user, plate.id, 1, foreign.id)


def test_image_for_other_product_is_rejected(db, user, plate):
    other_plate = make_product(db, name="Gravurplatte groß", engraving_width_mm=120, engraving_height_mm=90)
    other_plate.product_type = "customer_image"
    db.commit()
    image = make_image(db, user, other_plate)
    with pytest.raises(cart_service.ImageNotUsableError):
        cart_service.add_item(db, user, plate.id, 1, image.id)


def test_unknown_or_failed_image_is_rejected(db, user, plate):
    failed = make_image(db, user, plate, status="failed")
    for image_id in (999, failed.id):
        with pytest.raises(cart_service.ImageNotUsableError):
            cart_service.add_item(db, user, plate.id, 1, image_id)
    assert db.query(CartItem).count() == 0


def test_finished_product_with_image_is_rejected(db, user, product, plate):
    image = make_image(db, user, plate)
    with pytest.raises(cart_service.NoImageAllowedError):
        cart_service.add_item(db, user, product.id, 1, image.id)
