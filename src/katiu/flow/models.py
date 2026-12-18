"""Clases de Flow y lo que el recinto le paga a Kat en cada corte."""

import datetime as dt
from enum import StrEnum

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


class FlowStatus(StrEnum):
    PENDING = "pending"  # aún sin marcar
    GIVEN = "given"  # Kat la dio: cuenta para el corte
    SKIPPED = "skipped"  # no la dio (festivo, cancelada…): no cuenta


class FlowClass(SQLModel, table=True):
    """Una clase de Flow en una fecha. Salen solas (martes, miércoles y jueves)."""

    __tablename__ = "flow_classes"  # pyright: ignore[reportAssignmentType]
    # Dos clases a la misma hora el mismo día no existen: lo garantiza la BD.
    __table_args__ = (
        UniqueConstraint("date", "start_time", name="uq_flow_classes_date_start_time"),
    )

    id: int | None = Field(default=None, primary_key=True)
    date: dt.date = Field(index=True)
    start_time: dt.time
    duration_min: int = Field(default=45, ge=1)
    price_cents: int = Field(ge=0)  # copiado al crearla; editable por clase
    status: FlowStatus = FlowStatus.PENDING
    # Clase esporádica creada a mano (no sale del contrato de mar/mié/jue).
    extra: bool = Field(default=False, sa_column_kwargs={"server_default": "0"})
    # Quitada por Kat: no sale en ninguna lista ni cuenta. Se marca, no se borra, para que el
    # contrato no la vuelva a crear sola (ADR-0011). Se recupera desde «Clases quitadas».
    removed: bool = Field(default=False, sa_column_kwargs={"server_default": "0"})


class FlowPayment(SQLModel, table=True):
    """ "Flow me pagó": un ingreso del recinto asociado a un periodo de corte."""

    __tablename__ = "flow_payments"  # pyright: ignore[reportAssignmentType]

    id: int | None = Field(default=None, primary_key=True)
    # Periodo = día 1 del mes en que TERMINA (25 nov-24 dic → 2026-12-01, "diciembre").
    period: dt.date = Field(index=True)
    paid_on: dt.date
    amount_cents: int = Field(gt=0)
