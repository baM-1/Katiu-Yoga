"""Reglas de clases: horario recurrente, generación automática de la semana y clases extra.

Kat nunca "crea" las clases normales: salen solas del horario (ScheduleSlot). Solo crea a mano
las extra (un taller, una clase privada puntual).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlmodel import Session, col, func, select

from katiu.attendance.models import Attendance
from katiu.classes.models import ClassSession, Plan, PlanKind, ScheduleSlot
from katiu.classes.repository import ClassSessionRepository, PlanRepository, ScheduleSlotRepository
from katiu.core.money import format_eur
from katiu.payments.models import Payment

GENERATION_DAYS = 14  # siempre hay dos semanas de clases generadas por delante

WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


class ClassError(ValueError):
    pass


@dataclass(frozen=True)
class SessionCard:
    """Lo que necesita una tarjeta de clase en la pantalla Hoy."""

    session: ClassSession
    plan: Plan
    attendees: int


def generate_sessions(session: Session, start: date, days: int = GENERATION_DAYS) -> int:
    """Crea las clases del horario entre `start` y `start + days`. Idempotente: si una franja ya
    tiene su clase ese día, no la duplica. Devuelve cuántas creó."""
    slots = session.exec(select(ScheduleSlot).where(col(ScheduleSlot.active))).all()
    if not slots:
        return 0
    end = start + timedelta(days=days)
    in_range = session.exec(
        select(ClassSession).where(
            col(ClassSession.date) >= start,
            col(ClassSession.date) < end,
        )
    ).all()
    # Una franja con su clase ese día (aunque esté cancelada: cancelar no es "falta crearla")…
    existing = {(s.schedule_slot_id, s.date) for s in in_range if s.schedule_slot_id is not None}
    # …o ya hay otra clase activa a esa misma hora (p. ej. una movida ahí): no se duplica.
    taken = {(s.date, s.start_time) for s in in_range if not s.cancelled}
    plans = {p.id: p for p in session.exec(select(Plan)).all()}
    repo = ClassSessionRepository(session)
    created = 0
    for offset in range(days):
        day = start + timedelta(days=offset)
        for slot in slots:
            if slot.weekday != day.weekday() or (slot.id, day) in existing:
                continue
            if (day, slot.start_time) in taken:
                continue
            plan = plans[slot.plan_id]
            repo.add(
                ClassSession(
                    date=day,
                    start_time=slot.start_time,
                    duration_min=slot.duration_min,
                    plan_id=slot.plan_id,
                    price_cents=plan.price_cents,
                    location=slot.location,
                    schedule_slot_id=slot.id,
                )
            )
            created += 1
    if created:
        session.commit()
    return created


def _cards(session: Session, sessions: Sequence[ClassSession]) -> list[SessionCard]:
    if not sessions:
        return []
    ids = [s.id for s in sessions]
    counts: dict[int, int] = dict(
        session.exec(
            select(col(Attendance.class_session_id), func.count())
            .where(col(Attendance.class_session_id).in_(ids))
            .group_by(col(Attendance.class_session_id))
        ).all()
    )
    plans = {p.id: p for p in session.exec(select(Plan)).all()}
    return [SessionCard(s, plans[s.plan_id], counts.get(s.id or 0, 0)) for s in sessions]


def today_cards(session: Session, today: date) -> tuple[list[SessionCard], list[SessionCard]]:
    """(clases de hoy, próximas clases). Genera antes las que falten."""
    generate_sessions(session, today)
    # Las quitadas no salen: Kat las ve (y recupera) en «Clases quitadas».
    todays = [s for s in ClassSessionRepository(session).on_date(today) if not s.cancelled]
    upcoming = session.exec(
        select(ClassSession)
        .where(col(ClassSession.date) > today, col(ClassSession.cancelled).is_(False))
        .order_by(col(ClassSession.date), col(ClassSession.start_time))
        .limit(3)
    ).all()
    return _cards(session, todays), _cards(session, upcoming)


def past_cards(session: Session, now: datetime, days: int = 60) -> list[SessionCard]:
    """Clases particulares ya terminadas de los últimos `days` días, la más reciente primero.
    Para poder abrir una clase pasada y apuntar a quien vino (y lo que debe) a posteriori."""
    naive = now.replace(tzinfo=None)
    rows = session.exec(
        select(ClassSession)
        .where(
            col(ClassSession.date) <= naive.date(),
            col(ClassSession.date) >= naive.date() - timedelta(days=days),
            col(ClassSession.cancelled).is_(False),
        )
        .order_by(col(ClassSession.date).desc(), col(ClassSession.start_time).desc())
    ).all()
    ended = [
        s
        for s in rows
        if datetime.combine(s.date, s.start_time) + timedelta(minutes=s.duration_min) <= naive
    ]
    return _cards(session, ended)


def without_roll_call(session: Session, now: datetime, days: int = 30) -> list[SessionCard]:
    """Clases ya dadas en las que no hay nadie apuntado: «¿se te olvidó pasar lista?»."""
    return [c for c in past_cards(session, now, days) if c.attendees == 0]


def create_extra_class(
    session: Session,
    day: date,
    start: time,
    plan_id: int,
    duration_min: int = 60,
    price_cents: int | None = None,
) -> ClassSession:
    """Clase suelta fuera del horario. Con `price_cents`, ese precio manda para todos."""
    plan = PlanRepository(session).get(plan_id)
    if plan is None:
        raise ClassError("Ese tipo de clase no existe.")
    if price_cents is not None and price_cents <= 0:
        raise ClassError("El precio tiene que ser mayor que 0.")
    if duration_min < 15:
        raise ClassError("La clase tiene que durar al menos 15 minutos.")
    clash = session.exec(
        select(ClassSession).where(
            ClassSession.date == day,
            ClassSession.start_time == start,
            col(ClassSession.cancelled).is_(False),
        )
    ).first()
    if clash:
        raise ClassError(f"Ya hay una clase ese día a las {start:%H:%M}.")
    cls = ClassSessionRepository(session).add(
        ClassSession(
            date=day,
            start_time=start,
            duration_min=duration_min,
            plan_id=plan_id,
            price_cents=plan.price_cents if price_cents is None else price_cents,
            price_fixed=price_cents is not None,
            notes="Clase extra",
        )
    )
    session.commit()
    return cls


def add_slot(
    session: Session, weekday: int, start: time, plan_id: int, duration_min: int = 60
) -> ScheduleSlot:
    if not 0 <= weekday <= 6:
        raise ClassError("Día de la semana no válido.")
    if PlanRepository(session).get(plan_id) is None:
        raise ClassError("Ese tipo de clase no existe.")
    clash = session.exec(
        select(ScheduleSlot).where(
            col(ScheduleSlot.active),
            ScheduleSlot.weekday == weekday,
            ScheduleSlot.start_time == start,
        )
    ).first()
    if clash:
        raise ClassError(f"Ya hay una clase los {WEEKDAYS[weekday]} a las {start:%H:%M}.")
    slot = ScheduleSlotRepository(session).add(
        ScheduleSlot(weekday=weekday, start_time=start, plan_id=plan_id, duration_min=duration_min)
    )
    session.commit()
    return slot


def deactivate_slot(session: Session, slot_id: int, today: date) -> None:
    """Pausa una franja y retira sus clases futuras que aún no tengan a nadie apuntado."""
    slot = ScheduleSlotRepository(session).get(slot_id)
    if slot is None:
        raise ClassError("Ese horario no existe.")
    slot.active = False
    session.add(slot)
    future = session.exec(
        select(ClassSession).where(
            ClassSession.schedule_slot_id == slot_id, col(ClassSession.date) >= today
        )
    ).all()
    for cls in future:
        has_people = session.exec(
            select(Attendance.id).where(Attendance.class_session_id == cls.id)
        ).first()
        if not has_people:
            session.delete(cls)
    session.commit()


WEEKDAY_SHORT = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def _get_session(session: Session, class_id: int) -> ClassSession:
    cls = ClassSessionRepository(session).get(class_id)
    if cls is None:
        raise ClassError("Esa clase no existe.")
    return cls


def _attendees(session: Session, class_id: int) -> int:
    return session.exec(
        select(func.count()).select_from(Attendance).where(Attendance.class_session_id == class_id)
    ).one()


def _must_be_empty(session: Session, cls: ClassSession, verb: str) -> None:
    people = _attendees(session, cls.id or 0)
    if people:
        who = "1 persona marcada" if people == 1 else f"{people} personas marcadas"
        raise ClassError(f"Hay {who}. Quítalas de la lista antes de {verb} la clase.")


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


def restore_class(session: Session, class_id: int) -> ClassSession:
    """Recupera una clase quitada (vuelve vacía: la lista se borró al quitarla)."""
    cls = _get_session(session, class_id)
    if not cls.cancelled:
        raise ClassError("Esa clase no está quitada.")
    clash = session.exec(
        select(ClassSession).where(
            ClassSession.date == cls.date,
            ClassSession.start_time == cls.start_time,
            col(ClassSession.id) != cls.id,
            col(ClassSession.cancelled).is_(False),
        )
    ).first()
    if clash:
        raise ClassError(f"Ya hay otra clase ese día a las {cls.start_time:%H:%M}.")
    cls.cancelled = False
    session.add(cls)
    session.commit()
    return cls


def move_class(session: Session, class_id: int, day: date, start: time) -> ClassSession:
    """Mueve UNA clase (solo esa semana): cancela la original y crea una extra en la nueva fecha
    y hora con el mismo tipo, duración y lugar. Devuelve la nueva."""
    cls = _get_session(session, class_id)
    if cls.cancelled:
        raise ClassError("Esa clase está quitada. Recupérala antes de moverla.")
    if (day, start) == (cls.date, cls.start_time):
        raise ClassError("Es la misma fecha y hora. Elige otra.")
    _must_be_empty(session, cls, "mover")
    clash = session.exec(
        select(ClassSession).where(
            ClassSession.date == day,
            ClassSession.start_time == start,
            col(ClassSession.cancelled).is_(False),
        )
    ).first()
    if clash:
        raise ClassError(f"Ya hay una clase ese día a las {start:%H:%M}.")
    cls.cancelled = True
    session.add(cls)
    moved = ClassSessionRepository(session).add(
        ClassSession(
            date=day,
            start_time=start,
            duration_min=cls.duration_min,
            plan_id=cls.plan_id,
            price_cents=cls.price_cents,
            location=cls.location,
            notes=f"Movida desde el {WEEKDAY_SHORT[cls.date.weekday()]} "
            f"{cls.date:%d/%m} {cls.start_time:%H:%M}",
        )
    )
    session.commit()
    return moved


def change_slot(
    session: Session,
    slot_id: int,
    weekday: int,
    start: time,
    duration_min: int,
    today: date,
) -> ScheduleSlot:
    """Cambia una clase fija de día u hora para siempre (de aquí en adelante). Las próximas
    clases vacías de esa franja se quitan y se vuelven a crear con el horario nuevo; las que ya
    tienen gente marcada o están canceladas se respetan."""
    slot = ScheduleSlotRepository(session).get(slot_id)
    if slot is None or not slot.active:
        raise ClassError("Ese horario no existe.")
    if not 0 <= weekday <= 6:
        raise ClassError("Día de la semana no válido.")
    if duration_min < 15:
        raise ClassError("La clase tiene que durar al menos 15 minutos.")
    clash = session.exec(
        select(ScheduleSlot).where(
            col(ScheduleSlot.active),
            ScheduleSlot.weekday == weekday,
            ScheduleSlot.start_time == start,
            col(ScheduleSlot.id) != slot_id,
        )
    ).first()
    if clash:
        raise ClassError(f"Ya hay una clase los {WEEKDAYS[weekday]} a las {start:%H:%M}.")
    slot.weekday, slot.start_time, slot.duration_min = weekday, start, duration_min
    session.add(slot)
    future = session.exec(
        select(ClassSession).where(
            ClassSession.schedule_slot_id == slot_id,
            col(ClassSession.date) >= today,
            col(ClassSession.cancelled).is_(False),
        )
    ).all()
    for cls in future:
        if not _attendees(session, cls.id or 0):
            session.delete(cls)
    session.commit()
    generate_sessions(session, today)
    return slot


def active_slots(session: Session) -> list[tuple[ScheduleSlot, Plan]]:
    rows = session.exec(
        select(ScheduleSlot, Plan)
        .join(Plan, col(Plan.id) == ScheduleSlot.plan_id)
        .where(col(ScheduleSlot.active))
        .order_by(col(ScheduleSlot.weekday), col(ScheduleSlot.start_time))
    ).all()
    return [(s, p) for s, p in rows]


def confirm_class(session: Session, class_id: int) -> ClassSession:
    """«Confirmo» desde Hoy: Kat confirma que esa clase va. No cambia cobros ni asistencias."""
    cls = _get_session(session, class_id)
    if cls.cancelled:
        raise ClassError("Esa clase está cancelada.")
    cls.confirmed = True
    session.add(cls)
    session.commit()
    return cls


def bookable_plans(session: Session) -> list[Plan]:
    """Tipos de clase que se pueden poner en el horario o en una clase extra: solo clases
    sueltas activas (un bono no es un tipo de clase)."""
    return list(
        session.exec(
            select(Plan)
            .where(col(Plan.active), Plan.kind == PlanKind.DROP_IN)
            .order_by(col(Plan.id))
        ).all()
    )
