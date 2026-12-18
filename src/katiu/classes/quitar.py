"""Quitar clases particulares, pasadas o futuras (ADR-0011). Recuperar: service.restore_class."""

from dataclasses import dataclass
from datetime import date, timedelta

from sqlmodel import Session, col, func, select

from katiu.attendance.models import Attendance
from katiu.classes.models import ClassSession
from katiu.classes.service import ClassError, SessionCard, _cards, _get_session
from katiu.core.money import format_eur
from katiu.payments.models import Payment


@dataclass(frozen=True)
class RemovalImpact:
    """Lo que se pierde al quitar una clase: gente apuntada y dinero ya cobrado."""

    people: int
    paid_cents: int


class NeedsConfirmationError(ClassError):
    """Quitar la clase borraría cobros: Kat tiene que decir «sí, quitarla»."""

    def __init__(self, impact: RemovalImpact) -> None:
        self.impact = impact
        paid = format_eur(impact.paid_cents, decimals=False)
        super().__init__(f"Había {paid} cobrados en esta clase. Si la quitas, saldrán de Dinero.")


def removal_impact(session: Session, class_id: int) -> RemovalImpact:
    atts = session.exec(select(Attendance).where(Attendance.class_session_id == class_id)).all()
    ids = [a.id for a in atts]
    paid = session.exec(
        select(func.coalesce(func.sum(Payment.amount_cents), 0)).where(
            col(Payment.attendance_id).in_(ids)
        )
    ).one()
    return RemovalImpact(people=len(atts), paid_cents=int(paid))


def remove_class(session: Session, class_id: int, *, confirmed: bool = False) -> RemovalImpact:
    """Quita una clase, pasada o futura ("esta no la doy" / "esta no la di"). Desaparece de Hoy
    y de Clases pasadas, y su lista se borra (con sus cobros, si Kat lo confirma). La fila se
    marca, no se borra: si se borrara, el horario la volvería a crear (ADR-0011). Se recupera
    desde «Clases quitadas», vacía."""
    cls = _get_session(session, class_id)
    if cls.cancelled:
        raise ClassError("Esa clase ya está quitada.")
    impact = removal_impact(session, class_id)
    if impact.paid_cents and not confirmed:
        raise NeedsConfirmationError(impact)
    atts = session.exec(select(Attendance).where(Attendance.class_session_id == class_id)).all()
    ids = [a.id for a in atts]
    for payment in session.exec(select(Payment).where(col(Payment.attendance_id).in_(ids))).all():
        session.delete(payment)
    session.flush()
    for att in atts:
        session.delete(att)
    cls.cancelled = True
    session.add(cls)
    session.commit()
    return impact


def removed_classes(session: Session, today: date, days: int = 90) -> list[SessionCard]:
    """Clases quitadas (o movidas) de los últimos `days` días y las futuras, la más reciente
    primero: para recuperarlas si fue un error."""
    rows = session.exec(
        select(ClassSession)
        .where(
            col(ClassSession.cancelled).is_(True),
            col(ClassSession.date) >= today - timedelta(days=days),
        )
        .order_by(col(ClassSession.date).desc(), col(ClassSession.start_time).desc())
    ).all()
    return _cards(session, rows)
