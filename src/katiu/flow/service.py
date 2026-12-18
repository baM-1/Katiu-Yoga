"""Reglas de Flow: clases del contrato, periodos de corte (del 25 al 24) y pagos del recinto.

Las clases del contrato (mar/mié/jue) aparecen solas en la lista, pero NADA se marca solo:
Kat toca «Di» o «No di» en cada una. Hasta entonces quedan «por marcar» y no cuentan para el
corte (Kat lo pidió el 6 dic 2026: prefiere apuntarlo ella a que la app suponga).

Cómo funciona el corte: el periodo va del día 25 de un mes al 24 del siguiente, y se llama
como el mes en que TERMINA. Del 25 de noviembre al 24 de diciembre es "diciembre".
El día 24 es el último que cuenta; el 25 ya empieza el periodo nuevo.

Lo que Flow debe NO se guarda: se calcula (clases dadas x precio - pagos), igual que el saldo
de los alumnos. Así nunca hay dos números que se contradigan.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlmodel import Session, col, func, select

from katiu.flow.models import FlowClass, FlowPayment, FlowStatus
from katiu.settings import service as app_settings

# Valores del contrato. La hora y el precio se pueden cambiar clase a clase desde Flow, y el
# precio del contrato desde Más → Tarifas (se guarda en `app_settings`).
PRICE_CENTS = 2000  # 20 €: el precio por defecto si Kat no ha puesto otro
PRICE_KEY = "flow.price_cents"
START = time(9, 0)
DURATION_MIN = 45
WEEKDAYS = (1, 2, 3)  # martes, miércoles y jueves (0 = lunes)
CUTOFF_DAY = 25  # el día 25 empieza el periodo nuevo
AHEAD_DAYS = 14  # como el horario: siempre dos semanas generadas por delante

MONTHS = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]  # fmt: skip


class FlowError(ValueError):
    pass


# --- Periodos ------------------------------------------------------------------------------


def _add_months(first: date, n: int) -> date:
    index = first.year * 12 + first.month - 1 + n
    return date(index // 12, index % 12 + 1, 1)


def period_of(day: date) -> date:
    """El periodo al que pertenece un día, como el día 1 del mes en que termina.
    24 dic → diciembre · 25 dic → enero."""
    first = day.replace(day=1)
    return _add_months(first, 1) if day.day >= CUTOFF_DAY else first


def period_bounds(period: date) -> tuple[date, date]:
    """(primer día, último día) del periodo. diciembre 2026 → (25 nov 2026, 24 dic 2026)."""
    start = _add_months(period, -1).replace(day=CUTOFF_DAY)
    return start, period.replace(day=CUTOFF_DAY - 1)


def previous_period(period: date) -> date:
    return _add_months(period, -1)


def next_period(period: date) -> date:
    return _add_months(period, 1)


def period_name(period: date) -> str:
    return MONTHS[period.month - 1]


def parse_period(text: str) -> date | None:
    """ "2026-12" → date(2026, 12, 1). Cualquier otra cosa → None."""
    try:
        year, month = (int(x) for x in text.split("-"))
        return date(year, month, 1)
    except ValueError:
        return None


# --- Precio del contrato -------------------------------------------------------------------


def contract_price(session: Session) -> int:
    """Lo que paga Flow por clase ahora mismo (20 € si nadie lo ha cambiado)."""
    return app_settings.get_int(session, PRICE_KEY, PRICE_CENTS)


def set_contract_price(session: Session, price_cents: int, today: date) -> int:
    """Cambia el precio del contrato. Como con las tarifas, el pasado no se reescribe: solo
    cambian las clases del contrato de hoy en adelante que siguen sin marcar. Devuelve cuántas
    clases cambió."""
    if not 0 < price_cents <= 99_900:
        raise FlowError("El precio tiene que estar entre 1 y 999 €.")
    app_settings.set_int(session, PRICE_KEY, price_cents)
    future = session.exec(
        select(FlowClass).where(
            col(FlowClass.date) >= today,
            FlowClass.status == FlowStatus.PENDING,
            col(FlowClass.extra).is_(False),
        )
    ).all()
    for cls in future:
        cls.price_cents = price_cents
        session.add(cls)
    session.commit()
    return len(future)


# --- Clases --------------------------------------------------------------------------------


def generate(session: Session, today: date, *, ahead: int = AHEAD_DAYS) -> int:
    """Crea las clases de Flow desde el inicio del periodo actual hasta el final del periodo
    (o `ahead` días por delante, si es más). Idempotente: un día que ya tiene su clase
    (marcada o no) no se toca."""
    start, period_end = period_bounds(period_of(today))
    # Siempre el corte entero (para saber lo que se espera cobrar) y como mínimo `ahead` días.
    end = max(today + timedelta(days=ahead), period_end)
    # Solo cuentan las del contrato: una esporádica ese día no impide crear la de las 9:00.
    existing = set(
        session.exec(
            select(col(FlowClass.date)).where(
                col(FlowClass.date) >= start,
                col(FlowClass.date) <= end,
                col(FlowClass.extra).is_(False),
            )
        ).all()
    )
    price = contract_price(session)
    created = 0
    day = start
    while day <= end:
        if day.weekday() in WEEKDAYS and day not in existing:
            session.add(
                FlowClass(date=day, start_time=START, duration_min=DURATION_MIN, price_cents=price)
            )
            created += 1
        day += timedelta(days=1)
    if created:
        session.commit()
    return created


def create_extra(
    session: Session,
    day: date,
    start: time,
    duration_min: int = DURATION_MIN,
    price_cents: int | None = None,
) -> FlowClass:
    """Una clase de Flow esporádica (otro día, otra hora u otro precio). Sin precio, el del
    contrato. Nace sin marcar, como todas: Kat dirá si la dio."""
    if price_cents is None:
        price_cents = contract_price(session)
    if price_cents <= 0:
        raise FlowError("El precio tiene que ser mayor que 0.")
    if duration_min < 15:
        raise FlowError("La clase tiene que durar al menos 15 minutos.")
    clash = session.exec(
        select(FlowClass).where(FlowClass.date == day, FlowClass.start_time == start)
    ).first()
    if clash and clash.removed and clash.extra:
        session.delete(clash)  # una extra quitada no estorba: se sustituye por la nueva
        session.flush()
    elif clash and clash.removed:
        raise FlowError(
            f"Ese día a las {start:%H:%M} hay una clase quitada. Recupérala en «Clases quitadas»."
        )
    elif clash:
        raise FlowError(f"Ya hay una clase de Flow ese día a las {start:%H:%M}.")
    cls = FlowClass(
        date=day, start_time=start, duration_min=duration_min, price_cents=price_cents, extra=True
    )
    session.add(cls)
    session.commit()
    session.refresh(cls)
    return cls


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


def to_mark(session: Session, now: datetime, days: int = 45) -> list[FlowClass]:
    """Clases ya terminadas (de los últimos `days` días) que Kat aún no ha marcado."""
    naive = now.replace(tzinfo=None)
    rows = session.exec(
        select(FlowClass)
        .where(
            FlowClass.status == FlowStatus.PENDING,
            col(FlowClass.removed).is_(False),
            col(FlowClass.date) <= naive.date(),
            col(FlowClass.date) >= naive.date() - timedelta(days=days),
        )
        .order_by(col(FlowClass.date), col(FlowClass.start_time))
    ).all()
    return [c for c in rows if _ended(c, naive)]


def _ended(cls: FlowClass, naive_now: datetime) -> bool:
    end = datetime.combine(cls.date, cls.start_time) + timedelta(minutes=cls.duration_min)
    return end <= naive_now


def get_class(session: Session, class_id: int) -> FlowClass:
    cls = session.get(FlowClass, class_id)
    if cls is None:
        raise FlowError("Esa clase de Flow no existe.")
    return cls


def set_status(session: Session, class_id: int, status: FlowStatus) -> FlowClass:
    cls = get_class(session, class_id)
    cls.status = status
    session.add(cls)
    session.commit()
    return cls


def edit_class(session: Session, class_id: int, start: time, price_cents: int) -> FlowClass:
    """Cambia la hora o el precio de UNA clase (las demás siguen con el valor del contrato)."""
    if price_cents <= 0:
        raise FlowError("El precio tiene que ser mayor que 0.")
    cls = get_class(session, class_id)
    cls.start_time, cls.price_cents = start, price_cents
    session.add(cls)
    session.commit()
    return cls


def classes_between(session: Session, start: date, end: date) -> list[FlowClass]:
    return list(
        session.exec(
            select(FlowClass)
            .where(
                col(FlowClass.date) >= start,
                col(FlowClass.date) <= end,
                col(FlowClass.removed).is_(False),
            )
            .order_by(col(FlowClass.date), col(FlowClass.start_time))
        ).all()
    )


def upcoming(session: Session, today: date, limit: int = 3) -> list[FlowClass]:
    """Próximas clases (hoy incluido) que no estén marcadas como "no di"."""
    return list(
        session.exec(
            select(FlowClass)
            .where(
                col(FlowClass.date) >= today,
                FlowClass.status != FlowStatus.SKIPPED,
                col(FlowClass.removed).is_(False),
            )
            .order_by(col(FlowClass.date), col(FlowClass.start_time))
            .limit(limit)
        ).all()
    )


def given_totals(session: Session, start: date, end: date) -> tuple[int, int]:
    """(clases dadas, euros en céntimos) entre dos fechas, ambas incluidas."""
    count, cents = session.exec(
        select(func.count(), func.coalesce(func.sum(FlowClass.price_cents), 0)).where(
            col(FlowClass.date) >= start,
            col(FlowClass.date) <= end,
            FlowClass.status == FlowStatus.GIVEN,
            col(FlowClass.removed).is_(False),
        )
    ).one()
    return int(count), int(cents)


# --- Corte y pagos -------------------------------------------------------------------------


@dataclass(frozen=True)
class PeriodSummary:
    period: date
    start: date
    end: date
    classes: list[FlowClass]
    given: int
    skipped: int
    pending: int  # sin marcar
    owed_cents: int  # lo que Flow debe por las clases dadas
    paid_cents: int
    payments: list[FlowPayment]

    @property
    def name(self) -> str:
        return period_name(self.period)

    @property
    def balance_cents(self) -> int:
        """Lo que falta por cobrar (negativo = pagaron de más)."""
        return self.owed_cents - self.paid_cents

    def unmarked_until(self, today: date) -> int:
        """Clases ya pasadas (o de hoy) que siguen sin marcar: las que Kat tiene que revisar."""
        return sum(c.status == FlowStatus.PENDING and c.date <= today for c in self.classes)

    @property
    def is_paid(self) -> bool:
        return self.owed_cents > 0 and self.balance_cents <= 0


def summary(session: Session, period: date) -> PeriodSummary:
    start, end = period_bounds(period)
    classes = classes_between(session, start, end)
    payments = list(
        session.exec(
            select(FlowPayment)
            .where(FlowPayment.period == period)
            .order_by(col(FlowPayment.paid_on))
        ).all()
    )
    given = [c for c in classes if c.status == FlowStatus.GIVEN]
    return PeriodSummary(
        period=period,
        start=start,
        end=end,
        classes=classes,
        given=len(given),
        skipped=sum(c.status == FlowStatus.SKIPPED for c in classes),
        pending=sum(c.status == FlowStatus.PENDING for c in classes),
        owed_cents=sum(c.price_cents for c in given),
        paid_cents=sum(p.amount_cents for p in payments),
        payments=payments,
    )


def history(session: Session, today: date, months: int = 6) -> list[PeriodSummary]:
    """Los últimos periodos con clases dadas o pagos, del más reciente al más antiguo."""
    out: list[PeriodSummary] = []
    period = period_of(today)
    for _ in range(months):
        s = summary(session, period)
        if s.given or s.payments:
            out.append(s)
        period = previous_period(period)
    return out


def pending_cents(session: Session, today: date, months: int = 12) -> int:
    """Lo que Flow aún no ha pagado de las clases ya dadas, sumando todos los cortes (el que
    está en curso incluido)."""
    return sum(max(s.balance_cents, 0) for s in history(session, today, months))


def record_payment(session: Session, period: date, paid_on: date, amount_cents: int) -> FlowPayment:
    if amount_cents <= 0:
        raise FlowError("La cantidad tiene que ser mayor que 0.")
    payment = FlowPayment(period=period, paid_on=paid_on, amount_cents=amount_cents)
    session.add(payment)
    session.commit()
    session.refresh(payment)
    return payment


def delete_payment(session: Session, payment_id: int) -> FlowPayment:
    payment = session.get(FlowPayment, payment_id)
    if payment is None:
        raise FlowError("Ese pago no existe.")
    session.delete(payment)
    session.commit()
    return payment
