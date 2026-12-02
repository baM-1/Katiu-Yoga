"""Panel de Hoy: lo próximo que toca y los números del mes, comparados con el mes anterior.

Comparación justa: el mes en curso va a medias, así que lo comparamos con el MISMO tramo del
mes anterior (del 1 al 2 de diciembre contra del 1 al 2 de noviembre). Comparar dos días con un
mes entero siempre diría "¡bajón!", y sería mentira.

Particulares = las clases de Kat (las del horario y las extra). Flow = las clases por contrato,
que se cuentan por su corte (del 25 al 24), igual que en la pantalla Flow, para que los dos
números siempre coincidan.
"""

import calendar
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Literal

from sqlmodel import Session, col, func, select

from katiu.attendance.models import Attendance, AttendanceStatus
from katiu.classes.models import ClassSession, Plan
from katiu.flow import service as flow
from katiu.flow.models import FlowClass, FlowPayment, FlowStatus
from katiu.payments.models import Payment
from katiu.payments.service import money_overview
from katiu.students.models import Student

UPCOMING = 3
ANNIVERSARY_DAYS = 30


@dataclass(frozen=True)
class Trend:
    """Un número de ahora y el del mismo tramo del mes anterior."""

    now: int
    before: int

    @property
    def direction(self) -> Literal["up", "down", "same"]:
        if self.now == self.before:
            return "same"
        return "up" if self.now > self.before else "down"

    @property
    def pct(self) -> int | None:
        """Variación en %, redondeada. None si antes era 0 (no hay porcentaje posible)."""
        if self.before == 0:
            return None
        return round((self.now - self.before) * 100 / self.before)


@dataclass(frozen=True)
class NextClass:
    """Una clase próxima, particular o de Flow, con lo que necesita su tarjeta."""

    kind: Literal["particular", "flow"]
    id: int
    day: date
    start_time: time
    duration_min: int
    title: str
    confirmed: bool
    attendees: int = 0

    @property
    def sort_key(self) -> tuple[date, time]:
        return self.day, self.start_time


@dataclass(frozen=True)
class Anniversary:
    student: Student
    on: date
    years: int


@dataclass(frozen=True)
class Stats:
    month_name: str
    compare_label: str  # "1-2 nov"
    flow_period_name: str
    private_classes: Trend
    private_attendances: Trend
    private_students: Trend
    private_income: Trend
    flow_classes: Trend
    flow_income: Trend
    total_income: Trend
    flow_pending_cents: int
    anniversaries: list[Anniversary]
    money: "Money"

    @property
    def avg_attendance(self) -> str:
        """Media de personas por clase, con un decimal ("4,5")."""
        if not self.private_classes.now:
            return "\u2013"
        avg = self.private_attendances.now / self.private_classes.now
        return f"{avg:.1f}".replace(".", ",").removesuffix(",0")


@dataclass(frozen=True)
class Money:
    """El dinero en tres cajones, sin mezclarlos:

    - **Cobré:** lo que ya entró este mes (pagos de alumnos y de Flow, por fecha de pago).
    - **Me deben:** clases ya dadas y sin pagar. Alumnos = el total de la pantalla Dinero.
      Flow = cortes ya cerrados que aún no pagó (el corte en curso todavía no se le reclama).
    - **Espero cobrar:** lo que me deben + lo que Flow pagará por el corte en curso (clases
      dadas y las que quedan por dar, menos lo que ya haya pagado de ese corte).
    """

    collected_private: Trend
    collected_flow: Trend
    owed_private: int
    owed_flow: int
    flow_current: int  # corte en curso de Flow: dadas + por dar - pagado

    @property
    def collected(self) -> Trend:
        return Trend(
            self.collected_private.now + self.collected_flow.now,
            self.collected_private.before + self.collected_flow.before,
        )

    @property
    def owed(self) -> int:
        return self.owed_private + self.owed_flow

    @property
    def expected(self) -> int:
        return self.owed + self.flow_current

    @property
    def flow_share(self) -> int:
        """% de lo cobrado que viene de Flow (para la barra partida)."""
        total = self.collected.now
        return round(self.collected_flow.now * 100 / total) if total else 0


# --- Próximas clases -----------------------------------------------------------------------


def _ends_after(day: date, start: time, minutes: int, now: datetime) -> bool:
    end = datetime.combine(day, start) + timedelta(minutes=minutes)
    return end > now.replace(tzinfo=None)


def upcoming_private(session: Session, now: datetime) -> list[NextClass]:
    rows = session.exec(
        select(ClassSession, Plan)
        .join(Plan, col(Plan.id) == ClassSession.plan_id)
        .where(col(ClassSession.date) >= now.date(), col(ClassSession.cancelled).is_(False))
        .order_by(col(ClassSession.date), col(ClassSession.start_time))
        .limit(UPCOMING + 3)
    ).all()
    live = [(s, p) for s, p in rows if _ends_after(s.date, s.start_time, s.duration_min, now)]
    ids = [s.id for s, _ in live]
    counts: dict[int, int] = dict(
        session.exec(
            select(col(Attendance.class_session_id), func.count())
            .where(col(Attendance.class_session_id).in_(ids))
            .group_by(col(Attendance.class_session_id))
        ).all()
    )
    return [
        NextClass(
            kind="particular",
            id=s.id or 0,
            day=s.date,
            start_time=s.start_time,
            duration_min=s.duration_min,
            title=p.name.split(" · ")[0],
            confirmed=s.confirmed,
            attendees=counts.get(s.id or 0, 0),
        )
        for s, p in live[:UPCOMING]
    ]


def upcoming_flow(session: Session, now: datetime) -> list[NextClass]:
    rows = flow.upcoming(session, now.date(), limit=UPCOMING + 1)
    live = [c for c in rows if _ends_after(c.date, c.start_time, c.duration_min, now)]
    return [
        NextClass(
            kind="flow",
            id=c.id or 0,
            day=c.date,
            start_time=c.start_time,
            duration_min=c.duration_min,
            title="Flow",
            confirmed=c.status == FlowStatus.GIVEN,
        )
        for c in live[:UPCOMING]
    ]


def next_class(private: list[NextClass], flows: list[NextClass]) -> NextClass | None:
    """La más próxima de las dos listas (la que va resaltada con «Confirmo»)."""
    candidates = private[:1] + flows[:1]
    return min(candidates, key=lambda c: c.sort_key) if candidates else None


# --- Números del mes -----------------------------------------------------------------------


def _same_span_last_month(today: date) -> tuple[date, date]:
    first = today.replace(day=1)
    prev_first = (first - timedelta(days=1)).replace(day=1)
    last_day = calendar.monthrange(prev_first.year, prev_first.month)[1]
    return prev_first, prev_first.replace(day=min(today.day, last_day))


def _private_numbers(session: Session, start: date, end: date) -> tuple[int, int, int, int]:
    """(clases con gente, asistencias, alumnos distintos, ingresos en céntimos)."""
    in_span = (
        col(ClassSession.date) >= start,
        col(ClassSession.date) <= end,
        col(ClassSession.cancelled).is_(False),
    )
    join = col(ClassSession.id) == Attendance.class_session_id
    classes, students, income = session.exec(
        select(
            func.count(func.distinct(Attendance.class_session_id)),
            func.count(func.distinct(Attendance.student_id)),
            func.coalesce(func.sum(Attendance.price_cents), 0),
        )
        .select_from(Attendance)
        .join(ClassSession, join)
        .where(*in_span)
    ).one()
    attended = session.exec(
        select(func.count())
        .select_from(Attendance)
        .join(ClassSession, join)
        .where(*in_span, Attendance.status == AttendanceStatus.ATTENDED)
    ).one()
    return int(classes), int(attended), int(students), int(income)


def _flow_numbers(session: Session, today: date) -> tuple[tuple[int, int], tuple[int, int]]:
    """((clases, €) del corte actual hasta hoy, (clases, €) del mismo tramo del anterior)."""
    period = flow.period_of(today)
    start, _ = flow.period_bounds(period)
    prev_start, prev_end = flow.period_bounds(flow.previous_period(period))
    span_end = min(prev_start + (today - start), prev_end)
    return flow.given_totals(session, start, today), flow.given_totals(
        session, prev_start, span_end
    )


def anniversaries(session: Session, today: date) -> list[Anniversary]:
    """Alumnos activos que cumplen años con Katiu Yoga en los próximos 30 días."""
    out: list[Anniversary] = []
    students = session.exec(
        select(Student).where(col(Student.active), col(Student.started_on).is_not(None))
    ).all()
    for st in students:
        assert st.started_on is not None
        for year in (today.year, today.year + 1):
            try:
                on = st.started_on.replace(year=year)
            except ValueError:  # 29 de febrero en año no bisiesto
                on = date(year, 3, 1)
            years = year - st.started_on.year
            if years >= 1 and today <= on <= today + timedelta(days=ANNIVERSARY_DAYS):
                out.append(Anniversary(st, on, years))
                break
    return sorted(out, key=lambda a: a.on)


def _collected(session: Session, start: date, end: date) -> tuple[int, int]:
    """(cobrado de alumnos, cobrado de Flow) por fecha de pago, ambas incluidas."""
    private = session.exec(
        select(func.coalesce(func.sum(Payment.amount_cents), 0)).where(
            col(Payment.paid_on) >= start, col(Payment.paid_on) <= end
        )
    ).one()
    from_flow = session.exec(
        select(func.coalesce(func.sum(FlowPayment.amount_cents), 0)).where(
            col(FlowPayment.paid_on) >= start, col(FlowPayment.paid_on) <= end
        )
    ).one()
    return int(private), int(from_flow)


def money(session: Session, today: date) -> Money:
    prev_start, prev_end = _same_span_last_month(today)
    now_p, now_f = _collected(session, today.replace(day=1), today)
    before_p, before_f = _collected(session, prev_start, prev_end)
    current = flow.summary(session, flow.period_of(today))
    planned = sum(c.price_cents for c in current.classes if c.status != FlowStatus.SKIPPED)
    return Money(
        collected_private=Trend(now_p, before_p),
        collected_flow=Trend(now_f, before_f),
        owed_private=money_overview(session).total_cents,
        owed_flow=flow.pending_cents(session, today),
        flow_current=max(planned - current.paid_cents, 0),
    )


def month_stats(session: Session, today: date) -> Stats:
    first = today.replace(day=1)
    prev_start, prev_end = _same_span_last_month(today)
    now_p = _private_numbers(session, first, today)
    before_p = _private_numbers(session, prev_start, prev_end)
    (flow_n, flow_c), (flow_n0, flow_c0) = _flow_numbers(session, today)
    months = flow.MONTHS
    span = f"{prev_start.day}\u2013{prev_end.day}" if prev_start != prev_end else f"{prev_end.day}"
    return Stats(
        month_name=months[today.month - 1],
        compare_label=f"{span} {months[prev_start.month - 1][:3]}",
        flow_period_name=flow.period_name(flow.period_of(today)),
        private_classes=Trend(now_p[0], before_p[0]),
        private_attendances=Trend(now_p[1], before_p[1]),
        private_students=Trend(now_p[2], before_p[2]),
        private_income=Trend(now_p[3], before_p[3]),
        flow_classes=Trend(flow_n, flow_n0),
        flow_income=Trend(flow_c, flow_c0),
        total_income=Trend(now_p[3] + flow_c, before_p[3] + flow_c0),
        flow_pending_cents=flow.pending_cents(session, today),
        anniversaries=anniversaries(session, today),
        money=money(session, today),
    )


def has_flow(session: Session) -> bool:
    return session.exec(select(FlowClass.id)).first() is not None
