"""Tests für app/orders/order_service.py (US07 Task 4 und 5): Kasse und Bestellung abschließen.

Datenbank im Arbeitsspeicher (Fixture ``db`` aus conftest.py).
"""

from datetime import date

import pytest

from app import config
from app.accounts.models import Address, User
from app.catalog.models import Product, ProductImage
from app.orders import cart_service, order_service
from app.images.models import CustomerImage
from app.orders.models import CartItem, Order
from app.production.models import ProductionJob

# Ein Dienstag: + 5 Werktage = Dienstag der nächsten Woche
TUESDAY = date(2026, 12, 1)


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch):
    """Seit US09 erstellt jede Bestellung eine Rechnung: in einen Wegwerf-Ordner statt nach uploads/."""
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path))
    return tmp_path


def address(**changes) -> dict:
    data = {
        "salutation": "frau", "first_name": "Anna", "last_name": "Muster", "street": "Musterstraße",
        "house_number": "12a", "postal_code": "90402", "city": "Nürnberg",
    }
    data.update(changes)
    return data


def order_data(**changes) -> dict:
    data = {"shipping": address(), "billing_same_as_shipping": True, "billing": None, "payment_method": "paypal"}
    data.update(changes)
    return data


@pytest.fixture
def user(db):
    account = User(email="anna@example.de", password_hash="x", is_verified=True, first_name="Anna", last_name="Muster")
    account.addresses.append(Address(type="shipping", street="Musterstraße 12a", postal_code="90402", city="Nürnberg"))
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
def filled_cart(db, user):
    """Warenkorb mit 2 × X-Wing (24,90 €) und 1 × Telefonzelle (14,90 €) = 64,70 €."""
    xwing = make_product(db)
    xwing.images.append(ProductImage(file_path="img/produkte/x-wing-1.webp", sort_order=0))
    phone = make_product(db, name="Telefonzelle", price_cent=1490)
    db.commit()
    cart_service.add_item(db, user, xwing.id, 2)
    cart_service.add_item(db, user, phone.id, 1)
    return xwing, phone


# --------------------------------------------------------------------------- Normalfall


def test_place_order_saves_everything(db, user, filled_cart):
    xwing, phone = filled_cart
    order = order_service.place_order(db, user, order_data(), today=TUESDAY)

    assert order.status == "ordered"
    assert order.payment_method == "paypal"
    assert order.total_cent == 2 * 2490 + 1490
    assert order.expected_delivery == date(2026, 12, 8)
    assert order.ship_street == "Musterstraße 12a"
    assert (order.ship_postal_code, order.ship_city) == ("90402", "Nürnberg")
    lines = {item.product_id: (item.quantity, item.unit_price_cent) for item in order.items}
    assert lines == {xwing.id: (2, 2490), phone.id: (1, 1490)}


def test_cart_is_empty_afterwards(db, user, filled_cart):
    order_service.place_order(db, user, order_data())
    assert db.query(CartItem).filter_by(user_id=user.id).count() == 0
    assert cart_service.get_cart(db, user).item_count == 0


def test_billing_same_as_shipping_copies_address(db, user, filled_cart):
    order = order_service.place_order(db, user, order_data())
    assert (order.bill_first_name, order.bill_street, order.bill_city) == ("Anna", "Musterstraße 12a", "Nürnberg")


def test_different_billing_address(db, user, filled_cart):
    billing = address(first_name="Firma", last_name="Holzwerk", street="Am Ring", house_number="3", city="Fürth",
                      postal_code="90762")
    order = order_service.place_order(
        db, user, order_data(billing_same_as_shipping=False, billing=billing, payment_method="bank_transfer")
    )
    assert order.ship_city == "Nürnberg"
    assert (order.bill_first_name, order.bill_street, order.bill_city) == ("Firma", "Am Ring 3", "Fürth")
    response = order_service.to_response(db, order)
    assert response.billing_same_as_shipping is False
    assert response.payment_label == "Banküberweisung"


def test_response_for_confirmation(db, user, filled_cart):
    order = order_service.place_order(db, user, order_data(), today=TUESDAY)
    response = order_service.to_response(db, order)
    assert response.order_number == f"LF-{order.id:06d}"
    assert response.status_label == "eingegangen"
    assert response.item_count == 3
    assert response.shipping.country == "Deutschland"
    assert response.items[0].image == "img/produkte/x-wing-1.webp"
    assert response.items[0].line_total_cent == 4980


def test_shipping_address_can_differ_from_account(db, user, filled_cart):
    """Die Kasse ist vorbelegt, darf aber geändert werden. Das Konto bleibt dabei unverändert."""
    order = order_service.place_order(db, user, order_data(shipping=address(city="Erlangen", postal_code="91052")))
    assert order.ship_city == "Erlangen"
    assert user.addresses[0].city == "Nürnberg"


# --------------------------------------------------------------------------- Festgeschrieben


def test_prices_and_address_do_not_change_later(db, user, filled_cart):
    xwing, _ = filled_cart
    order = order_service.place_order(db, user, order_data())

    xwing.price_cent = 9999
    user.addresses[0].city = "Berlin"
    db.commit()

    db.refresh(order)
    assert order.total_cent == 2 * 2490 + 1490
    assert {item.unit_price_cent for item in order.items} == {2490, 1490}
    assert order.ship_city == "Nürnberg"
    assert order_service.to_response(db, order).total_cent == 6470


# --------------------------------------------------------------------------- Ungültige Eingaben


def test_invalid_address_fields_get_prefixed_names(db, user, filled_cart):
    with pytest.raises(order_service.OrderFieldError) as caught:
        order_service.place_order(db, user, order_data(shipping=address(postal_code="1234", street="Weg 5")))
    assert set(caught.value.errors) == {"ship_postal_code", "ship_street"}
    assert caught.value.detail[0]["loc"][0] == "body"


def test_empty_fields(db, user, filled_cart):
    with pytest.raises(order_service.OrderFieldError) as caught:
        order_service.place_order(db, user, order_data(shipping=address(first_name="  ", city="")))
    assert caught.value.errors["ship_first_name"] == "Bitte fülle dieses Feld aus."
    assert "ship_city" in caught.value.errors


def test_billing_is_checked_only_when_different(db, user, filled_cart):
    with pytest.raises(order_service.OrderFieldError) as caught:
        order_service.place_order(db, user, order_data(billing_same_as_shipping=False, billing=None))
    assert {"bill_first_name", "bill_postal_code"} <= set(caught.value.errors)
    # gleiche Adresse: ein kaputtes billing-Feld spielt keine Rolle
    order = order_service.place_order(db, user, order_data(billing=address(postal_code="x")))
    assert order.bill_postal_code == "90402"


@pytest.mark.parametrize("method", ["", "kreditkarte", None])
def test_payment_method_must_be_known(db, user, filled_cart, method):
    with pytest.raises(order_service.OrderFieldError) as caught:
        order_service.place_order(db, user, order_data(payment_method=method))
    assert caught.value.errors == {"payment_method": order_service.MSG_PAYMENT_MISSING}


def test_foreign_postal_code_is_rejected(db, user, filled_cart):
    """Nur Lieferungen innerhalb Deutschlands: österreichische PLZ (4 Ziffern) gibt es nicht."""
    with pytest.raises(order_service.OrderFieldError) as caught:
        order_service.place_order(db, user, order_data(shipping=address(postal_code="1010")))
    assert "ship_postal_code" in caught.value.errors


def test_nothing_saved_on_invalid_input(db, user, filled_cart):
    with pytest.raises(order_service.OrderFieldError):
        order_service.place_order(db, user, order_data(payment_method=""))
    assert db.query(Order).count() == 0
    assert cart_service.get_cart(db, user).item_count == 3


# --------------------------------------------------------------------------- Grenzfälle


def test_empty_cart_is_rejected(db, user):
    with pytest.raises(order_service.EmptyCartError):
        order_service.place_order(db, user, order_data())
    assert db.query(Order).count() == 0


def test_sold_out_product_blocks_order(db, user, filled_cart):
    xwing, _ = filled_cart
    xwing.is_sold_out = True
    db.commit()
    with pytest.raises(order_service.UnavailableItemsError) as caught:
        order_service.place_order(db, user, order_data())
    assert caught.value.names == ["X-Wing"]
    assert db.query(Order).count() == 0
    assert cart_service.get_cart(db, user).item_count == 3  # Warenkorb bleibt


def test_hidden_product_blocks_order(db, user, filled_cart):
    _, phone = filled_cart
    phone.is_hidden = True
    db.commit()
    with pytest.raises(order_service.UnavailableItemsError):
        order_service.place_order(db, user, order_data())


def test_customer_image_product_without_image_blocks_order(db, user):
    """Bis US07 Task 3 kommt so eine Position nicht über die API in den Warenkorb, hier direkt angelegt."""
    product = Product(name="Gravurplatte", width_mm=100, height_mm=100, price_cent=1990, product_type="customer_image")
    db.add(product)
    db.commit()
    db.add(CartItem(user_id=user.id, product_id=product.id, quantity=1))
    db.commit()
    with pytest.raises(order_service.UnavailableItemsError):
        order_service.place_order(db, user, order_data())


def test_second_order_needs_new_cart(db, user, filled_cart):
    order_service.place_order(db, user, order_data())
    with pytest.raises(order_service.EmptyCartError):
        order_service.place_order(db, user, order_data())


@pytest.mark.parametrize(
    ("start", "expected"),
    [
        (date(2026, 12, 1), date(2026, 12, 8)),   # Dienstag → Dienstag
        (date(2026, 12, 4), date(2026, 12, 11)),  # Freitag → Freitag
        (date(2026, 12, 5), date(2026, 12, 11)),  # Samstag → Freitag
        (date(2026, 12, 6), date(2026, 12, 11)),  # Sonntag → Freitag
    ],
)
def test_add_business_days_skips_weekends(start, expected):
    assert order_service.add_business_days(start, 5) == expected


def test_add_zero_business_days():
    assert order_service.add_business_days(TUESDAY, 0) == TUESDAY


# --------------------------------------------------------------------------- Rechte


def test_other_customer_cannot_see_order(db, user, other_user, filled_cart):
    order = order_service.place_order(db, user, order_data())
    with pytest.raises(order_service.OrderNotFoundError):
        order_service.get_order(db, other_user, order.id)
    assert order_service.get_order(db, user, order.id).id == order.id


def test_unknown_order_gives_not_found(db, user):
    with pytest.raises(order_service.OrderNotFoundError):
        order_service.get_order(db, user, 999)


def test_order_only_takes_own_cart(db, user, other_user, filled_cart):
    xwing, _ = filled_cart
    cart_service.add_item(db, other_user, xwing.id, 5)
    order = order_service.place_order(db, user, order_data())
    assert sum(item.quantity for item in order.items) == 3
    assert cart_service.get_cart(db, other_user).item_count == 5  # fremder Warenkorb bleibt


# --------------------------------------------------------------------------- Rechnung (US09 Task 3)


def test_invoice_is_created_with_the_order(db, user, filled_cart, upload_dir):
    order = order_service.place_order(db, user, order_data())
    assert order.invoice_path == f"invoices/RE-{order.id:06d}.pdf"
    assert (upload_dir / order.invoice_path).read_bytes().startswith(b"%PDF")
    assert order_service.to_response(db, order).invoice_url == f"/api/orders/{order.id}/invoice"


def test_delivery_is_production_plus_shipping_days():
    """US09: 3 Werktage Produktion + 2 Werktage Versand."""
    assert order_service.PRODUCTION_BUSINESS_DAYS == 3
    assert order_service.SHIPPING_BUSINESS_DAYS == 2
    assert order_service.DELIVERY_BUSINESS_DAYS == 5


# --------------------------------------------------------------------------- Anrede (US07)


def test_salutation_is_saved_for_shipping_and_billing(db, user, filled_cart):
    billing = address(salutation="herr", first_name="Ben", last_name="Holz")
    order = order_service.place_order(db, user, order_data(billing_same_as_shipping=False, billing=billing))
    assert (order.ship_salutation, order.bill_salutation) == ("frau", "herr")
    response = order_service.to_response(db, order)
    assert (response.shipping.salutation, response.billing.salutation) == ("Frau", "Herr")


def test_same_billing_address_copies_salutation(db, user, filled_cart):
    order = order_service.place_order(db, user, order_data())
    assert order.bill_salutation == "frau"


@pytest.mark.parametrize("value", ["", "dr", None])
def test_salutation_is_required(db, user, filled_cart, value):
    with pytest.raises(order_service.OrderFieldError) as caught:
        order_service.place_order(db, user, order_data(shipping=address(salutation=value)))
    assert caught.value.errors == {"ship_salutation": order_service.MSG_SALUTATION_MISSING}


def test_billing_salutation_is_checked_when_different(db, user, filled_cart):
    with pytest.raises(order_service.OrderFieldError) as caught:
        order_service.place_order(
            db, user, order_data(billing_same_as_shipping=False, billing=address(salutation=""))
        )
    assert caught.value.errors == {"bill_salutation": order_service.MSG_SALUTATION_MISSING}


@pytest.mark.parametrize(("value", "label"), [("frau", "Frau"), ("herr", "Herr"), ("divers", ""), ("keine", ""), (None, "")])
def test_salutation_label_only_for_frau_and_herr(value, label):
    """Bei "Divers" und "Keine Angabe" steht nur der Name in der Anschrift; alte Bestellungen haben keine Anrede."""
    assert order_service.salutation_label(value) == label


# --------------------------------------------------------------------------- Adresse im Konto speichern (US07)


def test_save_address_updates_account(db, user, filled_cart):
    new_address = address(salutation="divers", first_name="Alex", last_name="Neu", street="Am Ring",
                          house_number="3", postal_code="91052", city="Erlangen")
    order_service.place_order(db, user, order_data(shipping=new_address, save_address=True))
    db.refresh(user)
    assert (user.salutation, user.first_name, user.last_name) == ("divers", "Alex", "Neu")
    assert len(user.addresses) == 1  # geändert, nicht zusätzlich angelegt
    stored = user.addresses[0]
    assert (stored.street, stored.postal_code, stored.city) == ("Am Ring 3", "91052", "Erlangen")


def test_save_address_creates_missing_account_address(db, other_user, filled_cart):
    """Konto ohne Lieferadresse (z. B. sehr altes Testkonto): sie wird angelegt."""
    xwing, _ = filled_cart
    cart_service.add_item(db, other_user, xwing.id, 1)
    order_service.place_order(db, other_user, order_data(save_address=True))
    db.refresh(other_user)
    assert [entry.street for entry in other_user.addresses if entry.type == "shipping"] == ["Musterstraße 12a"]


def test_without_save_address_account_stays(db, user, filled_cart):
    order_service.place_order(db, user, order_data(shipping=address(salutation="herr", city="Erlangen")))
    db.refresh(user)
    assert user.salutation is None
    assert user.addresses[0].city == "Nürnberg"


def test_save_address_never_uses_billing_address(db, user, filled_cart):
    billing = address(first_name="Firma", last_name="Holzwerk", city="Fürth", postal_code="90762")
    order_service.place_order(
        db, user, order_data(billing_same_as_shipping=False, billing=billing, save_address=True)
    )
    db.refresh(user)
    assert (user.first_name, user.addresses[0].city) == ("Anna", "Nürnberg")


def test_invalid_input_does_not_touch_account(db, user, filled_cart):
    with pytest.raises(order_service.OrderFieldError):
        order_service.place_order(db, user, order_data(shipping=address(city="Erlangen"), save_address=True,
                                                       payment_method=""))
    db.refresh(user)
    assert user.addresses[0].city == "Nürnberg"


# --------------------------------------------------------------------------- Produktionsauftrag (US07 / US08 #8)


def test_paying_creates_production_job(db, user, filled_cart):
    order = order_service.place_order(db, user, order_data())
    jobs = db.query(ProductionJob).all()
    assert [(job.order_id, job.status) for job in jobs] == [(order.id, "pending")]


def test_one_production_job_per_order(db, user, filled_cart):
    xwing, _ = filled_cart
    first = order_service.place_order(db, user, order_data())
    cart_service.add_item(db, user, xwing.id, 1)
    second = order_service.place_order(db, user, order_data(payment_method="bank_transfer"))
    assert sorted(job.order_id for job in db.query(ProductionJob)) == sorted([first.id, second.id])


def test_no_production_job_without_order(db, user, other_user, filled_cart):
    with pytest.raises(order_service.OrderFieldError):
        order_service.place_order(db, user, order_data(payment_method=""))
    with pytest.raises(order_service.EmptyCartError):
        order_service.place_order(db, other_user, order_data())
    assert db.query(ProductionJob).count() == 0


def test_quantity_with_customer_image_is_kept_for_production(db, user):
    """Menge 3 mit eigenem Bild: eine Position, dieselbe Bildkonfiguration wird 3-mal produziert."""
    plate = Product(name="Gravurplatte", width_mm=100, height_mm=100, price_cent=1990, product_type="customer_image")
    db.add(plate)
    db.commit()
    image = CustomerImage(user_id=user.id, product_id=plate.id, original_path="customer-images/a.png",
                          chosen_variant="background_removed", status="ready")
    db.add(image)
    db.commit()
    cart_service.add_item(db, user, plate.id, 3, image.id)

    order = order_service.place_order(db, user, order_data())
    assert [(item.customer_image_id, item.quantity) for item in order.items] == [(image.id, 3)]
    assert order.total_cent == 3 * 1990
    assert db.query(ProductionJob).filter_by(order_id=order.id).count() == 1
