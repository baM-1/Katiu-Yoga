"""Consultas de Flow que no son reglas: aquí vive el SQL suelto del tema."""

from collections.abc import Sequence
from datetime import date

from sqlmodel import Session, col, select

from katiu.flow.models import FlowClass


def removed_since(session: Session, day: date) -> Sequence[FlowClass]:
    """Clases de Flow quitadas desde `day`, la más reciente primero."""
    stmt = (
        select(FlowClass)
        .where(col(FlowClass.removed).is_(True), col(FlowClass.date) >= day)
        .order_by(col(FlowClass.date).desc(), col(FlowClass.start_time).desc())
    )
    return session.exec(stmt).all()
