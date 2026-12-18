"""Pantalla Hoy: lo próximo (con «Confirmo»), las clases de hoy y los números del mes."""

from datetime import date, time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from katiu.audit import service as audit
from katiu.audit.models import AuditAction, AuditTarget
from katiu.classes import quitar, service
from katiu.core import clock
from katiu.core.money import to_cents
from katiu.core.security import verify_csrf
from katiu.core.templating import templates
from katiu.core.text import first_name
from katiu.core.web import CurrentUser, DbSession
from katiu.dashboard import service as dashboard
from katiu.flow import quitar as flow_quitar
from katiu.flow import service as flow

router = APIRouter()
write = APIRouter(dependencies=[Depends(verify_csrf)])


def _greeting(hour: int) -> str:
    if hour < 13:
        return "Buenos días"
    return "Buenas tardes" if hour < 21 else "Buenas noches"


@router.get("/", response_class=HTMLResponse)
def today(request: Request, db: DbSession, user: CurrentUser, error: str = "") -> Response:
    return _today_page(
        request, db, user, error="No se pudo confirmar esa clase." if error else None
    )


def _today_page(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    *,
    error: str | None = None,
    form: dict[str, str] | None = None,
    status: int = 200,
) -> Response:
    now = clock.now()
    todays, upcoming = service.today_cards(db, now.date())
    flow.generate(db, now.date())
    forgotten = service.without_roll_call(db, now)
    flow_to_mark = flow.to_mark(db, now)
    private = dashboard.upcoming_private(db, now)
    flows = dashboard.upcoming_flow(db, now)
    hero = dashboard.next_class(private, flows)
    # La clase resaltada no se repite en las listas de abajo.
    hero_key = (hero.kind, hero.id) if hero else None
    return templates.TemplateResponse(
        request,
        "today.html",
        {
            "section": "hoy",
            "greeting": f"{_greeting(now.hour)}, {first_name(user.display_name)}",
            "today": now.date(),
            "todays": [c for c in todays if ("particular", c.session.id) != hero_key],
            "has_schedule": bool(todays or upcoming),
            "hero": hero,
            "private": [c for c in private if (c.kind, c.id) != hero_key],
            "flows": [c for c in flows if (c.kind, c.id) != hero_key],
            "stats": dashboard.month_stats(db, now.date()),
            "error": error,
            "plans": service.bookable_plans(db),
            "forgotten": forgotten,
            "flow_price": flow.contract_price(db),
            "flow_to_mark": flow_to_mark,
            "flow_key": lambda d: f"{flow.period_of(d):%Y-%m}",
            "form": form or {},
        },
        status_code=status,
    )


@router.get("/clases-pasadas", response_class=HTMLResponse)
def past_classes(request: Request, db: DbSession, user: CurrentUser) -> Response:
    """Clases particulares ya dadas (últimos 60 días): para apuntar a posteriori quién vino."""
    return templates.TemplateResponse(
        request,
        "past.html",
        {"section": "hoy", "cards": service.past_cards(db, clock.now()), "today": clock.today()},
    )


@router.get("/clases-quitadas", response_class=HTMLResponse)
def removed_classes(request: Request, db: DbSession, user: CurrentUser) -> Response:
    """Clases quitadas (particulares y Flow): para recuperarlas si fue sin querer."""
    today = clock.today()
    items = [
        {
            "kind": "particular",
            "id": c.session.id,
            "date": c.session.date,
            "start": c.session.start_time,
            "title": c.plan.name.split(" · ")[0],
        }
        for c in quitar.removed_classes(db, today)
    ] + [
        {
            "kind": "flow",
            "id": c.id,
            "date": c.date,
            "start": c.start_time,
            "title": "Flow" + (" · extra" if c.extra else ""),
        }
        for c in flow_quitar.removed_classes(db, today)
    ]
    items.sort(key=lambda i: (i["date"], i["start"]), reverse=True)
    return templates.TemplateResponse(
        request, "removed.html", {"section": "mas", "items": items, "today": today}
    )


@write.post("/clases/{class_id}/confirmar")
def confirm(db: DbSession, user: CurrentUser, class_id: int) -> Response:
    try:
        service.confirm_class(db, class_id)
    except service.ClassError:
        return RedirectResponse("/?error=1", status_code=303)
    return RedirectResponse("/", status_code=303)


@write.post("/clases/nueva")
def new_class(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    kind: Annotated[Literal["particular", "flow"], Form()],
    day: Annotated[date, Form()],
    start_time: Annotated[time, Form()],
    duration_min: Annotated[str, Form()] = "",
    price: Annotated[str, Form()] = "",
    plan_id: Annotated[int | None, Form()] = None,
) -> Response:
    """«+ Nueva clase» en Hoy: una clase esporádica, particular o de Flow, con su precio."""
    form = {"kind": kind, "day": day.isoformat(), "start_time": f"{start_time:%H:%M}"}
    form |= {"price": price, "duration_min": duration_min}
    try:
        cents = to_cents(price) if price.strip() else None
        minutes = int(duration_min) if duration_min.strip() else None
    except ValueError:
        return _today_page(
            request, db, user, error="Revisa el precio y los minutos.", form=form, status=422
        )
    try:
        if kind == "flow":
            fc = flow.create_extra(
                db,
                day,
                start_time,
                minutes or flow.DURATION_MIN,
                cents,
            )
            periodo = f"{flow.period_of(fc.date):%Y-%m}"
            return RedirectResponse(f"/flow?periodo={periodo}#c-{fc.id}", status_code=303)
        if plan_id is None:
            raise service.ClassError("Elige el tipo de clase.")
        cls = service.create_extra_class(db, day, start_time, plan_id, minutes or 60, cents)
    except (service.ClassError, flow.FlowError) as exc:
        return _today_page(request, db, user, error=str(exc), form=form, status=422)
    audit.record(db, user.id, AuditAction.EXTRA_CLASS, AuditTarget.CLASS, cls.id)
    return RedirectResponse(f"/clases/{cls.id}", status_code=303)
