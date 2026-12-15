"""Endpunkte der Kundenliste für Mitarbeiter (US13).

    GET /api/employee/customers?suche=…&status=…   Liste mit Suche und Filter   200 / 401 / 403
    GET /api/employee/customers/{id}               Stammdaten eines Kunden      200 / 401 / 403 / 404

Nur für Mitarbeiter und Admins (require_employee aus dependencies.py).
Logik: customer_service.py.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.accounts import customer_service
from app.accounts.customer_schemas import CustomerDetail, CustomerListResponse
from app.accounts.dependencies import require_employee
from app.accounts.models import User
from app.database import get_db

router = APIRouter(prefix="/api/employee/customers", tags=["Kundenliste (Mitarbeiter)"])


@router.get("", response_model=CustomerListResponse)
def list_customers(
    suche: str = "",
    status: str = "",
    db: Session = Depends(get_db),
    employee: User = Depends(require_employee),
):
    """Alle Kunden, gefiltert nach Suche (Name, E-Mail, PLZ, Ort, Kundennummer) und Status."""
    return customer_service.list_customers(db, suche, status)


@router.get("/{customer_id}", response_model=CustomerDetail)
def get_customer(customer_id: int, db: Session = Depends(get_db), employee: User = Depends(require_employee)):
    """Stammdaten und Bestellungen eines Kunden."""
    try:
        return customer_service.get_customer(db, customer_id)
    except customer_service.CustomerNotFoundError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
