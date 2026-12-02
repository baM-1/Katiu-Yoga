"""Flow: periodos del 25 al 24, clases automáticas, «di / no di», pagos y el panel de Hoy."""

from datetime import date, datetime, time

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, select

from katiu.attendance.models import Attendance
from katiu.attendance.service import toggle_attendance, toggle_paid
from katiu.classes.models import ClassSession, Plan
from katiu.core import clock
from katiu.dashboard import service as dashboard
from katiu.flow import service as flow
from katiu.flow.models import FlowClass, FlowStatus
from katiu.students.models import Student

TODAY = date(2026, 12, 2)  # miércoles


@pytest.fixture
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> date:
    moment = datetime(2026, 12, 2, 8, 0, tzinfo=clock.tz())
    monkeypatch.setattr(clock, "now", lambda: moment)
    monkeypatch.setattr(clock, "today", lambda: moment.date())
    return moment.date()


@pytest.mark.parametrize(
    ("day", "period"),
    [
        (date(2026, 11, 24), date(2026, 11, 1)),  # el 24 todavía es del periodo de noviembre
        (date(2026, 11, 25), date(2026, 12, 1)),  # el 25 ya es "diciembre"
        (date(2026, 12, 24), date(2026, 12, 1)),
        (date(2026, 12, 25), date(2027, 1, 1)),  # cambio de año
    ],
)
def test_periodo_va_del_25_al_24_y_se_llama_como_el_mes_en_que_termina(
    day: date, period: date
) -> None:
    assert flow.period_of(day) == period


def test_limites_del_periodo() -> None:
    assert flow.period_bounds(date(2026, 12, 1)) == (date(2026, 11, 25), date(2026, 12, 24))
    assert flow.period_bounds(date(2027, 1, 1)) == (date(2026, 12, 25), date(2027, 1, 24))
    assert flow.period_name(date(2026, 12, 1)) == "diciembre"


def test_genera_martes_miercoles_y_jueves_sin_duplicar(session: Session) -> None:
    created = flow.generate(session, TODAY, ahead=0)
    days = [c.date for c in session.exec(select(FlowClass).order_by(FlowClass.date)).all()]
    # Siempre el corte entero: del mié 25 nov al jue 24 dic, mar/mié/jue = 14 clases.
    assert days[:4] == [
        date(2026, 11, 25),
        date(2026, 11, 26),
        date(2026, 12, 1),
        date(2026, 12, 2),
    ]
    assert days[-1] == date(2026, 12, 24) and created == len(days) == 14
    assert flow.generate(session, TODAY, ahead=0) == 0  # idempotente
    first = session.exec(select(FlowClass)).first()
    assert first and first.price_cents == 2000 and first.start_time == time(9, 0)
    assert first.duration_min == 45


def test_corte_cuenta_solo_las_dadas_y_resta_los_pagos(session: Session) -> None:
    flow.generate(session, TODAY, ahead=0)
    classes = session.exec(select(FlowClass).order_by(FlowClass.date)).all()
    flow.set_status(session, classes[0].id or 0, FlowStatus.GIVEN)
    flow.set_status(session, classes[1].id or 0, FlowStatus.SKIPPED)  # festivo
    flow.set_status(session, classes[2].id or 0, FlowStatus.GIVEN)
    flow.edit_class(session, classes[2].id or 0, time(9, 30), 2500)  # precio puntual

    dec = date(2026, 12, 1)
    s = flow.summary(session, dec)
    assert (s.given, s.skipped, s.pending, s.owed_cents) == (2, 1, 11, 4500)
    assert s.unmarked_until(TODAY) == 1 and not s.is_paid

    flow.record_payment(session, dec, date(2026, 12, 26), 4500)
    assert flow.summary(session, dec).is_paid
    # El corte en curso no cuenta como "por cobrar" en Hoy; uno ya cerrado, sí.
    assert flow.pending_cents(session, TODAY) == 0
    assert flow.pending_cents(session, date(2026, 12, 28)) == 0


def test_pantalla_flow_marcar_y_apuntar_pago(logged: TestClient, fixed_today: date) -> None:
    page = logged.get("/flow")
    assert page.status_code == 200
    assert "Corte de diciembre" in page.text and "Flow me pagó" in page.text

    res = logged.post("/flow/clases/1/estado", data={"estado": "given"}, follow_redirects=False)
    assert res.status_code == 303 and res.headers["location"].endswith("#c-1")
    assert "20 €" in logged.get("/flow").text

    res = logged.post(
        "/flow/pagos",
        data={"periodo": "2026-12", "paid_on": "2026-12-26", "amount": "60"},
        follow_redirects=False,
    )
    assert res.status_code == 303
    assert "Pagado" in logged.get("/flow?periodo=2026-12").text

    bad = logged.post(
        "/flow/pagos", data={"periodo": "2026-12", "paid_on": "2026-12-26", "amount": "abc"}
    )
    assert bad.status_code == 422 and "no es válida" in bad.text


def test_volver_solo_a_pantallas_propias(logged: TestClient, fixed_today: date) -> None:
    logged.get("/flow")
    res = logged.post(
        "/flow/clases/1/estado",
        data={"estado": "given", "volver": "https://malo.example"},
        follow_redirects=False,
    )
    assert res.headers["location"].startswith("/flow")


def test_hoy_resalta_la_mas_proxima_y_confirmo(
    logged: TestClient, session: Session, friday_class: ClassSession, fixed_today: date
) -> None:
    page = logged.get("/")
    assert page.status_code == 200
    # Hoy (mié 2 dic, 8:00) la más próxima es Flow a las 9:00, antes que la del viernes.
    assert "Lo próximo · Flow" in page.text and "Confirmo" in page.text
    flow_today = session.exec(select(FlowClass).where(FlowClass.date == fixed_today)).one()

    res = logged.post(
        f"/flow/clases/{flow_today.id}/estado",
        data={"estado": "given", "volver": "/"},
        follow_redirects=False,
    )
    assert res.headers["location"] == "/"
    session.refresh(flow_today)
    assert flow_today.status == FlowStatus.GIVEN
    assert "Confirmada y contada" in logged.get("/").text

    res = logged.post(f"/clases/{friday_class.id}/confirmar", follow_redirects=False)
    assert res.status_code == 303
    session.refresh(friday_class)
    assert friday_class.confirmed


def test_estadisticas_separan_particulares_y_flow_y_comparan(
    session: Session, friday_class: ClassSession, students: list[Student]
) -> None:
    # 13 nov (mes anterior) fuera del tramo 1-2: no cuenta para la comparación.
    for st in students[:2]:
        toggle_attendance(session, friday_class.id or 0, st.id or 0)
    stats = dashboard.month_stats(session, TODAY)
    assert stats.private_classes.before == 0  # el 13 nov queda fuera de "1\u20132 nov"
    assert stats.compare_label == "1\u20132 nov"

    later = dashboard.month_stats(session, date(2026, 12, 20))
    assert later.private_classes.before == 1
    assert later.private_attendances.before == 2
    assert later.private_income.before == 6000

    flow.generate(session, TODAY, ahead=0)
    for c in session.exec(select(FlowClass)).all():
        flow.set_status(session, c.id or 0, FlowStatus.GIVEN)
    stats = dashboard.month_stats(session, TODAY)
    assert stats.flow_classes.now == 4 and stats.flow_income.now == 8000
    assert stats.total_income.now == stats.private_income.now + 8000
    assert stats.flow_period_name == "diciembre"


def test_tendencia() -> None:
    assert dashboard.Trend(12, 10).pct == 20
    assert dashboard.Trend(5, 10).direction == "down"
    assert dashboard.Trend(3, 0).pct is None


def test_aniversarios_proximos(session: Session) -> None:
    session.add(Student(full_name="Ana Aniversario", started_on=date(2025, 12, 10)))
    session.add(Student(full_name="Bea Nueva", started_on=date(2026, 12, 5)))  # aún no cumple
    session.add(Student(full_name="Carla Lejos", started_on=date(2024, 3, 1)))
    session.commit()
    found = dashboard.anniversaries(session, TODAY)
    assert [(a.student.full_name, a.years) for a in found] == [("Ana Aniversario", 1)]


def test_css_y_js_llevan_version_para_no_usar_cache_vieja(logged: TestClient) -> None:
    html = logged.get("/").text
    assert "css/components.css?v=" in html and "js/app.js?v=" in html


def test_las_clases_que_ya_terminaron_cuentan_solas_como_dadas(session: Session) -> None:
    flow.generate(session, TODAY, ahead=0)
    # Mié 2 dic a las 9:30: la de hoy (9:00-9:45) aún no ha terminado.
    assert flow.settle(session, datetime(2026, 12, 2, 9, 30)) == 3
    assert flow.settle(session, datetime(2026, 12, 2, 9, 45)) == 1
    s = flow.summary(session, date(2026, 12, 1))
    assert (s.given, s.owed_cents) == (4, 8000)  # del 25 nov al 2 dic: 4 clases = 80 €
    # Una marcada «No di» no se vuelve a dar por dada.
    first = s.classes[0]
    flow.set_status(session, first.id or 0, FlowStatus.SKIPPED)
    flow.settle(session, datetime(2026, 12, 3, 12, 0))
    session.refresh(first)
    assert first.status == FlowStatus.SKIPPED


def test_nueva_clase_esporadica_de_flow_con_su_precio(
    logged: TestClient, session: Session, fixed_today: date
) -> None:
    res = logged.post(
        "/clases/nueva",
        data={"kind": "flow", "day": "2026-12-02", "start_time": "18:00", "price": "25"},
        follow_redirects=False,
    )
    assert res.status_code == 303 and res.headers["location"].startswith("/flow?periodo=2026-12")
    extra = session.exec(select(FlowClass).where(col(FlowClass.extra))).one()
    assert (extra.price_cents, extra.duration_min) == (2500, 45)
    # La esporádica no impide que salga la del contrato de ese día.
    logged.get("/flow")
    assert len(session.exec(select(FlowClass).where(FlowClass.date == fixed_today)).all()) == 2
    dup = logged.post(
        "/clases/nueva", data={"kind": "flow", "day": "2026-12-02", "start_time": "18:00"}
    )
    assert dup.status_code == 422 and "Ya hay una clase de Flow" in dup.text


def test_nueva_clase_particular_con_precio_manda_sobre_la_tarifa(
    logged: TestClient,
    session: Session,
    group_plan: Plan,
    students: list[Student],
    fixed_today: date,
) -> None:
    res = logged.post(
        "/clases/nueva",
        data={
            "kind": "particular",
            "day": "2026-12-05",
            "start_time": "11:00",
            "price": "15",
            "duration_min": "90",
            "plan_id": str(group_plan.id),
        },
        follow_redirects=False,
    )
    assert res.status_code == 303
    cls = session.exec(select(ClassSession).where(ClassSession.date == date(2026, 12, 5))).one()
    assert cls.price_fixed and cls.price_cents == 1500 and cls.duration_min == 90
    students[0].default_plan_id = group_plan.id  # su tarifa normal (30 €) no manda aquí
    session.add(students[0])
    session.commit()
    toggle_attendance(session, cls.id or 0, students[0].id or 0)
    att = session.exec(select(Attendance).where(Attendance.class_session_id == cls.id)).one()
    assert att.price_cents == 1500

    bad = logged.post(
        "/clases/nueva",
        data={"kind": "particular", "day": "2026-12-05", "start_time": "12:00", "price": "x"},
    )
    assert bad.status_code == 422 and "Revisa el precio" in bad.text


def test_dinero_por_fuente_cobre_me_deben_si_cobro_todo(
    session: Session, friday_class: ClassSession, students: list[Student]
) -> None:
    # Alumnos: dos vinieron el 13 nov, una pagó el 1 dic y la otra debe 30 €.
    for st in students[:2]:
        toggle_attendance(session, friday_class.id or 0, st.id or 0)
    toggle_paid(session, friday_class.id or 0, students[0].id or 0, date(2026, 12, 1))
    # Flow: noviembre pagado menos 40 € (pagado el 1 dic); diciembre: 4 clases dadas = 80 €.
    flow.generate(session, date(2026, 11, 20), ahead=0)
    flow.generate(session, TODAY)
    flow.settle(session, datetime(2026, 12, 2, 12, 0))
    nov = flow.summary(session, date(2026, 11, 1))
    flow.record_payment(session, date(2026, 11, 1), date(2026, 12, 1), nov.owed_cents - 4000)

    m = dashboard.money(session, TODAY)
    assert (m.private.collected.now, m.private.owed, m.private.total) == (3000, 3000, 6000)
    assert m.private.collected_share == 50
    assert m.flow.collected.now == nov.owed_cents - 4000
    assert m.flow.owed == 4000 + 8000  # lo que falta de noviembre + lo dado en diciembre
    assert m.flow.total == m.flow.collected.now + 12000


def test_dinero_muestra_bloques_y_cortes_de_flow(logged: TestClient, fixed_today: date) -> None:
    logged.get("/flow")  # crea las clases; las del 25 nov al 1 dic ya terminaron
    page = logged.get("/dinero")
    assert page.status_code == 200
    assert "Si cobro todo" in page.text and "Flow · cortes" in page.text
    assert "Diciembre 2026" in page.text and "60 €" in page.text  # 3 clases dadas

    res = logged.post(
        "/flow/pagos",
        data={"periodo": "2026-12", "paid_on": "2026-12-02", "amount": "60", "volver": "/dinero"},
        follow_redirects=False,
    )
    assert res.headers["location"].startswith("/dinero")
    assert "Pagado" in logged.get("/dinero").text
