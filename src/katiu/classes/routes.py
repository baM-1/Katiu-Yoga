"""Pantalla Hoy: lo próximo (con «Confirmo»), las clases de hoy y los números del mes."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from katiu.classes import service
from katiu.core import clock
from katiu.core.security import verify_csrf
from katiu.core.templating import templates
from katiu.core.text import first_name
from katiu.core.web import CurrentUser, DbSession
from katiu.dashboard import service as dashboard
from katiu.flow import service as flow

router = APIRouter()
write = APIRouter(dependencies=[Depends(verify_csrf)])


def _greeting(hour: int) -> str:
    if hour < 13:
        return "Buenos días"
    return "Buenas tardes" if hour < 21 else "Buenas noches"


@router.get("/", response_class=HTMLResponse)
def today(request: Request, db: DbSession, user: CurrentUser, error: str = "") -> Response:
    now = clock.now()
    todays, upcoming = service.today_cards(db, now.date())
    flow.generate(db, now.date())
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
            "error": error == "1",
        },
    )


@write.post("/clases/{class_id}/confirmar")
def confirm(db: DbSession, user: CurrentUser, class_id: int) -> Response:
    try:
        service.confirm_class(db, class_id)
    except service.ClassError:
        return RedirectResponse("/?error=1", status_code=303)
    return RedirectResponse("/", status_code=303)
