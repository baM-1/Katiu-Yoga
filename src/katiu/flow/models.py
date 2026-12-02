"""Clases de Flow y lo que el recinto le paga a Kat en cada corte."""

import datetime as dt
from enum import StrEnum

from sqlmodel import Field, SQLModel


class FlowStatus(StrEnum):
    PENDING = "pending"  # aún sin marcar
    GIVEN = "given"  # Kat la dio: cuenta para el corte
    SKIPPED = "skipped"  # no la dio (festivo, cancelada…): no cuenta


class FlowClass(SQLModel, table=True):
    """Una clase de Flow en una fecha. Salen solas (martes, miércoles y jueves)."""

    __tablename__ = "flow_classes"  # pyright: ignore[reportAssignmentType]

    id: int | None = Field(default=None, primary_key=True)
    # Una clase de Flow por día: así la generación automática nunca la duplica.
    date: dt.date = Field(index=True, unique=True)
    start_time: dt.time
    duration_min: int = Field(default=45, ge=1)
    price_cents: int = Field(ge=0)  # copiado al crearla; editable por clase
    status: FlowStatus = FlowStatus.PENDING


class FlowPayment(SQLModel, table=True):
    """ "Flow me pagó": un ingreso del recinto asociado a un periodo de corte."""

    __tablename__ = "flow_payments"  # pyright: ignore[reportAssignmentType]

    id: int | None = Field(default=None, primary_key=True)
    # Periodo = día 1 del mes en que TERMINA (25 nov-24 dic → 2026-12-01, "diciembre").
    period: dt.date = Field(index=True)
    paid_on: dt.date
    amount_cents: int = Field(gt=0)
