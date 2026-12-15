"""Startpunkt von LaserFlow.

Starten (im Repo-Ordner, mit aktiver .venv):
    uvicorn app.main:app --reload
Danach im Browser: http://127.0.0.1:8000
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.accounts.account_router import router as account_router
from app.accounts.account_service import anonymize_pending_accounts
from app.accounts.customer_router import router as customer_router
from app.accounts.employee_router import router as employee_router
from app.accounts.router import router as accounts_router
from app.catalog.admin_router import router as product_admin_router
from app.catalog.router import router as catalog_router
from app.contact.router import router as contact_router
from app.images.router import router as images_router
from app.orders.cart_router import router as cart_router
from app.orders.history_router import router as order_history_router
from app.orders.order_router import router as order_router
from app.orders.invoice_router import router as invoice_router
from app.orders.overview_router import router as order_overview_router
from app.orders.cancel_router import router as order_cancel_router
from app import config
from app.database import SessionLocal, init_db

# Nur bei SQLite (lokale Datei) legt die App die Tabellen beim Start selbst an.
# Bei Neon (Postgres) macht das Alembic (`alembic upgrade head`), nicht der App-Start.
# Sonst könnten Code und Datenbank unbemerkt auseinanderlaufen.
if config.is_sqlite():
    init_db()

# Gelöschte Konten anonymisieren, deren Bestellungen inzwischen alle versendet sind (US10).
with SessionLocal() as startup_db:
    anonymize_pending_accounts(startup_db)

app = FastAPI(title="LaserFlow")

# Router der Fachmodule (Endpunkte unter /api/...). Neue Router hier ergänzen,
# immer VOR app.mount("/") weiter unten.
app.include_router(accounts_router)  # /api/auth/... (Registrieren, Bestätigen, Anmelden)
app.include_router(account_router)  # /api/account/... (Mein Konto, US10)
app.include_router(employee_router)  # /api/admin/employees/... (Mitarbeiter verwalten, US15)
app.include_router(customer_router)  # /api/employee/customers/... (Kundenliste für Mitarbeiter, US13)
app.include_router(catalog_router)  # /api/products/... (Katalog, US01)
app.include_router(product_admin_router)  # /api/products/... anlegen, bearbeiten, Dateien (Produkte verwalten, US14)
app.include_router(images_router)  # /api/images/... (Kundenbilder hochladen, US04)
app.include_router(cart_router)  # /api/cart/... (Warenkorb, US07)
app.include_router(order_history_router)  # GET /api/orders/... (Bestellhistorie, US09)
app.include_router(order_router)  # /api/orders/... (Kasse und Bestellung, US07)
app.include_router(invoice_router)  # /api/orders/{id}/invoice (Rechnung als PDF, US09)
app.include_router(order_cancel_router)  # POST /api/orders/{id}/cancel (Kunde storniert, US12)
app.include_router(order_overview_router)  # /api/employee/orders/... (Bestellübersicht für Mitarbeiter, US11)
app.include_router(contact_router)  # POST /api/contact (Kontaktformular im Impressum, USxx)


class FrontendFiles(StaticFiles):
    """Liefert das Frontend aus und verbietet dem Browser, alte Dateien ungefragt zu benutzen.

    Warum: Ohne diesen Header behält der Browser JavaScript-Dateien eine Weile im Zwischenspeicher.
    Nach einer Änderung (z. B. an js/modules/api-client.js) lief dann noch der alte Code.
    "no-cache" heißt: Der Browser fragt jedes Mal kurz nach, ob sich die Datei geändert hat.
    Ist sie gleich, kommt nur "304 Not Modified" zurück, das kostet fast nichts.
    """

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


# Frontend ausliefern (HTML, CSS, JS, Bilder). Muss als Letztes stehen,
# weil "/" sonst alle anderen Pfade überdecken würde.
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/", FrontendFiles(directory=FRONTEND_DIR, html=True), name="frontend")
