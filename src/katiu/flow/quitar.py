"""Quitar y recuperar clases de Flow (ADR-0011)."""

from datetime import date, timedelta

from sqlmodel import Session, col, select

from katiu.flow.models import FlowClass
from katiu.flow.service import FlowError, get_class


def remove_class(session: Session, class_id: int) -> FlowClass:
    """Quita una clase de Flow, pasada o futura, del contrato o extra: deja de verse y no
    cuenta para el corte. Se marca, no se borra, para que el contrato no la vuelva a crear."""
    cls = get_class(session, class_id)
    if cls.removed:
        raise FlowError("Esa clase ya está quitada.")
    cls.removed = True
    session.add(cls)
    session.commit()
    return cls


def restore_class(session: Session, class_id: int) -> FlowClass:
    """Recupera una clase quitada, tal como estaba (Di / No di / sin marcar)."""
    cls = get_class(session, class_id)
    if not cls.removed:
        raise FlowError("Esa clase no está quitada.")
    cls.removed = False
    session.add(cls)
    session.commit()
    return cls


def removed_classes(session: Session, today: date, days: int = 90) -> list[FlowClass]:
    """Clases de Flow quitadas (últimos `days` días y futuras), la más reciente primero."""
    return list(
        session.exec(
            select(FlowClass)
            .where(
                col(FlowClass.removed).is_(True),
                col(FlowClass.date) >= today - timedelta(days=days),
            )
            .order_by(col(FlowClass.date).desc(), col(FlowClass.start_time).desc())
        ).all()
    )
