"""Rechnung in der Bestellung (US09 Task 3)

Neue Spalten in ``orders``:
    invoice_path        Schlüssel der PDF-Datei im Speicher (app/storage.py), z. B. "invoices/RE-000042.pdf"
    invoice_created_at  Zeitpunkt, zu dem die Rechnung erstellt wurde

Beide dürfen leer sein: Bestellungen von vor dieser Migration haben noch keine Rechnung.
Sie wird beim ersten Abruf nachträglich erzeugt (invoice_service.get_invoice_pdf).

Nur generische SQLAlchemy-Typen, damit die Migration auf SQLite und Postgres (Neon) läuft.
Das Entfernen läuft über batch_alter_table, weil SQLite Spalten sonst nicht löschen kann.
Gegen Neon erst nach dem Merge und nach Absprache im Team ausführen: `alembic upgrade head`.

Revision ID: 5b2e9c41a7d3
Revises: d48f76725dcb
Create Date: 2026-12-01 12:30:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5b2e9c41a7d3'
down_revision: Union[str, Sequence[str], None] = 'd48f76725dcb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Fügt orders.invoice_path und orders.invoice_created_at hinzu."""
    op.add_column('orders', sa.Column('invoice_path', sa.String(length=500), nullable=True))
    op.add_column('orders', sa.Column('invoice_created_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    """Entfernt die beiden Spalten wieder."""
    with op.batch_alter_table('orders') as batch_op:
        batch_op.drop_column('invoice_created_at')
        batch_op.drop_column('invoice_path')
