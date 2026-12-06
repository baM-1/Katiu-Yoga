"""Ajustes que Kat cambia desde la app (no desde el código): pares clave → valor."""

from sqlmodel import Field, SQLModel


class AppSetting(SQLModel, table=True):
    """Un ajuste guardado. Hoy: el precio de Flow por contrato (`flow.price_cents`).

    Clave → valor en texto: añadir un ajuste nuevo no necesita migración, solo una clave."""

    __tablename__ = "app_settings"  # pyright: ignore[reportAssignmentType]

    key: str = Field(primary_key=True, max_length=60)
    value: str = Field(max_length=200)
