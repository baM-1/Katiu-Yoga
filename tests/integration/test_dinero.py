"""Dinero: quién debe sale de las asistencias sin pagar, y se puede cobrar desde ahí."""

from datetime import date, time

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from katiu.attendance import service as attendance
from katiu.classes import service as classes
from katiu.classes.models import ClassSession, Plan
from katiu.payments import service as money
from katiu.payments.models import PaymentMethod
from katiu.payments.service import balance_cents
from katiu.students.models import Student

TODAY = date(2026, 11, 24)


def test_sin_deudas_nadie_sale(session: Session, students: list[Student]) -> None:
    assert money.money_overview(session).debtors == []


def test_quien_vino_y_no_pago_sale_en_dinero(
    session: Session, friday_class: ClassSession, students: list[Student], group_plan: Plan
) -> None:
    ana, bea, carla, _ = students
    later = classes.create_extra_class(session, date(2026, 11, 20), time(9, 0), group_plan.id or 0)
    for cls in (friday_class, later):
        attendance.toggle_attendance(session, cls.id or 0, ana.id or 0)
    attendance.toggle_attendance(session, friday_class.id or 0, bea.id or 0)
    attendance.toggle_paid(session, friday_class.id or 0, bea.id or 0, TODAY)  # Bea pagó
    attendance.toggle_attendance(session, friday_class.id or 0, carla.id or 0)
    carla.active = False  # aunque ya no venga, si debe, Kat lo tiene que ver
    session.add(carla)
    session.commit()

    o = money.money_overview(session)
    assert [d.student.full_name for d in o.debtors] == ["Ana Prueba", "Carla Inventada"]
    ana_debt = o.debtors[0]
    assert ana_debt.balance_cents == 6000 == balance_cents(session, ana.id or 0)
    assert len(ana_debt.unpaid) == 2 and ana_debt.since == friday_class.date
    assert o.total_cents == 9000 and o.unpaid_count == 3


def test_cobrar_una_y_todo(
    session: Session, friday_class: ClassSession, students: list[Student], group_plan: Plan
) -> None:
    ana = students[0]
    later = classes.create_extra_class(session, date(2026, 11, 20), time(9, 0), group_plan.id or 0)
    for cls in (friday_class, later):
        attendance.toggle_attendance(session, cls.id or 0, ana.id or 0)
    first = money.money_overview(session).debtors[0].unpaid[0].attendance

    money.collect_attendance(session, first.id or 0, TODAY, PaymentMethod.CASH)
    assert balance_cents(session, ana.id or 0) == 3000
    try:
        money.collect_attendance(session, first.id or 0, TODAY, PaymentMethod.CASH)
        raise AssertionError("no debe cobrar dos veces")
    except money.PaymentError:
        pass

    assert money.collect_all(session, ana.id or 0, TODAY, PaymentMethod.CASH) == 1
    assert balance_cents(session, ana.id or 0) == 0
    assert money.money_overview(session).debtors == []


def test_pantalla_dinero(
    logged: TestClient, session: Session, friday_class: ClassSession, students: list[Student]
) -> None:
    empty = logged.get("/dinero")
    assert empty.status_code == 200 and "Ningún alumno te debe nada" in empty.text

    ana = students[0]
    ana.phone_e164 = "+34600111222"
    session.add(ana)
    session.commit()
    logged.post(f"/clases/{friday_class.id}/alumnos/{ana.id}/asistencia")

    page = logged.get("/dinero")
    assert "Ana Prueba" in page.text and "Me deben" in page.text and "30 €" in page.text
    assert "wa.me/34600111222?text=" in page.text

    res = logged.post(f"/dinero/alumnos/{ana.id}/cobrar-todo", follow_redirects=False)
    assert res.status_code == 303 and res.headers["location"] == "/dinero?ok=todo"
    assert "Ningún alumno te debe nada" in logged.get("/dinero?ok=todo").text


def test_dinero_del_mes_no_mezcla_cobros_de_meses_anteriores(
    logged: TestClient,
    session: Session,
    students: list[Student],
    group_plan: Plan,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """El caso de Kat: 219 € cobrados en diciembre por clases de noviembre + 63 € de diciembre
    sin pagar salían como «282 € de diciembre». Ahora diciembre son 63 €."""
    from katiu.core import clock

    monkeypatch.setattr(clock, "today", lambda: date(2026, 12, 9))
    ana, bea, carla, _ = students
    nov = classes.create_extra_class(session, date(2026, 11, 27), time(9, 0), group_plan.id or 0)
    dec = classes.create_extra_class(session, date(2026, 12, 4), time(9, 0), group_plan.id or 0)
    for st in (ana, bea, carla):
        attendance.toggle_attendance(session, nov.id or 0, st.id or 0)
        attendance.toggle_paid(session, nov.id or 0, st.id or 0, date(2026, 12, 2))
        attendance.toggle_attendance(session, dec.id or 0, st.id or 0)

    ledger = money.month_ledger(session, date(2026, 12, 1), date(2026, 12, 31))
    assert [c.session.id for c in ledger.classes] == [dec.id]
    assert ledger.paid_cents == 0 and ledger.owed_cents == ledger.value_cents == 9000
    assert ledger.earlier_collected_cents == 9000 and ledger.earlier_owed_cents == 0

    page = logged.get("/dinero")
    assert page.status_code == 200
    assert "Particulares · clases de diciembre" in page.text and "mes en curso" in page.text
    assert "De meses anteriores" in page.text and "cobré 90 € en diciembre" in page.text
    nov_page = logged.get("/dinero?mes=2026-11")
    assert (
        "Noviembre 2026" in nov_page.text and "Particulares · clases de noviembre" in nov_page.text
    )
    assert "pagó el 2 dic" in nov_page.text
    # El futuro no tiene dinero: se queda en el mes en curso.
    assert "Diciembre 2026" in logged.get("/dinero?mes=2027-03").text

    att = ledger.classes[0].lines[0].attendance
    res = logged.post(
        f"/dinero/asistencias/{att.id}/cobrar",
        data={"mes": "2026-12"},
        follow_redirects=False,
    )
    assert res.status_code == 303 and res.headers["location"].endswith("mes=2026-12#clases-del-mes")
