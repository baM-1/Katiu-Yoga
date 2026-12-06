"""Leer y guardar ajustes de la app. Si un ajuste no está guardado, vale su valor por defecto."""

from sqlmodel import Session

from katiu.settings.models import AppSetting


def get_int(session: Session, key: str, default: int) -> int:
    row = session.get(AppSetting, key)
    if row is None:
        return default
    try:
        return int(row.value)
    except ValueError:
        return default


def set_int(session: Session, key: str, value: int) -> None:
    row = session.get(AppSetting, key) or AppSetting(key=key, value="")
    row.value = str(value)
    session.add(row)
    session.commit()
