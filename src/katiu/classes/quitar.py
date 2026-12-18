"""Quitar clases particulares, pasadas o futuras (ADR-0011). Recuperar: service.restore_class."""

from dataclasses import dataclass
from datetime import date, timedelta

from sqlmodel import Session

from katiu.attendance import service as attendance
from katiu.classes.repository import ClassSessionRepository
from katiu.classes.service import ClassError, SessionCard, _cards, _get_session
from katiu.core.money import format_eur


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


def remove_class(session: Session, class_id: int, *, confirmed: bool = False) -> RemovalImpact:
    """Quita una clase, pasada o futura ("esta no la doy" / "esta no la di"). Desaparece de Hoy
    y de Clases pasadas, y su lista se borra (con sus cobros, si Kat lo confirma). La fila se
    marca, no se borra: si se borrara, el horario la volvería a crear (ADR-0011). Se recupera
    desde «Clases quitadas», vacía."""
    cls = _get_session(session, class_id)
    if cls.cancelled:
        raise ClassError("Esa clase ya está quitada.")
    totals = attendance.totals(session, class_id)
    impact = RemovalImpact(people=totals.people, paid_cents=totals.collected_cents)
    if impact.paid_cents and not confirmed:
        raise NeedsConfirmationError(impact)
    attendance.clear_roll(session, class_id)
    cls.cancelled = True
    session.add(cls)
    session.commit()
    return impact


def removed_classes(session: Session, today: date, days: int = 90) -> list[SessionCard]:
    """Clases quitadas (o movidas) de los últimos `days` días y las futuras, la más reciente
    primero: para recuperarlas si fue un error."""
    rows = ClassSessionRepository(session).removed_since(today - timedelta(days=days))
    return _cards(session, rows)
