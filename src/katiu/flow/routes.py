"""Pantalla Flow: marcar las clases dadas, ver el corte del periodo y apuntar lo que paga Flow."""

from datetime import date, time
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from katiu.audit import service as audit
from katiu.audit.models import AuditAction, AuditTarget
from katiu.core import clock
from katiu.core.money import to_cents
from katiu.core.security import verify_csrf
from katiu.core.templating import templates
from katiu.core.web import CurrentUser, DbSession
from katiu.flow import quitar, service
from katiu.flow.models import FlowClass, FlowStatus

router = APIRouter(prefix="/flow")
write = APIRouter(prefix="/flow", dependencies=[Depends(verify_csrf)])

MESSAGES = {
    "pago": "¡Pago apuntado! Flow y tú, en perfecto equilibrio (tadasana).",
    "borrado": "Pago borrado.",
    "editada": "Clase cambiada. Solo esa; las demás siguen igual.",
    "nueva": "Clase extra de Flow creada. Cuando la des, toca «Di» y entra en el corte.",
    "recuperada": "Clase recuperada, tal como estaba.",
    "quitada": "Clase quitada. Si fue sin querer, la tienes en Más → Clases quitadas.",
}

# Solo se puede volver a pantallas propias (nada de redirecciones a webs ajenas).
SAFE_RETURNS = {"/", "/flow", "/dinero"}


def _key(period: date) -> str:
    return f"{period:%Y-%m}"


def _page(
    request: Request,
    db: DbSession,
    period: date,
    *,
    message: str | None = None,
    error: str | None = None,
    form: dict[str, str] | None = None,
    status: int = 200,
) -> Response:
    today = clock.today()
    service.generate(db, today)
    current = service.period_of(today)
    return templates.TemplateResponse(
        request,
        "flow.html",
        {
            "section": "flow",
            "today": today,
            "s": service.summary(db, period),
            "is_current": period == current,
            "prev_key": _key(service.previous_period(period)),
            "next_key": _key(service.next_period(period)) if period < current else None,
            "period_key": _key(period),
            "history": [h for h in service.history(db, today) if h.period != period],
            "period_name": service.period_name,
            "message": message,
            "error": error,
            "form": form or {},
            "contract_price": service.contract_price(db),
            "Status": FlowStatus,
        },
        status_code=status,
    )


@router.get("", response_class=HTMLResponse)
def flow(
    request: Request, db: DbSession, user: CurrentUser, periodo: str = "", ok: str = ""
) -> Response:
    period = service.parse_period(periodo) or service.period_of(clock.today())
    return _page(request, db, period, message=MESSAGES.get(ok))


def _back(volver: str, period: date | None, anchor: str = "", ok: str = "") -> RedirectResponse:
    if volver == "/":
        return RedirectResponse("/", status_code=303)
    if volver == "/dinero":
        return RedirectResponse("/dinero?ok=flow#flow", status_code=303)
    query = [f"periodo={_key(period)}"] if period else []
    if ok:
        query.append(f"ok={ok}")
    url = "/flow" + ("?" + "&".join(query) if query else "") + (f"#{anchor}" if anchor else "")
    return RedirectResponse(url, status_code=303)


@write.post("/clases/nueva")
def new_class(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    day: Annotated[date, Form()],
    start_time: Annotated[time, Form()],
    duration_min: Annotated[str, Form()] = "",
    price: Annotated[str, Form()] = "",
) -> Response:
    """Clase extra de Flow (cubrir otro día u otra hora), creada desde la propia pestaña Flow."""
    form = {"day": day.isoformat(), "start_time": f"{start_time:%H:%M}"}
    form |= {"price": price, "duration_min": duration_min}
    period = service.period_of(day)
    try:
        cents = to_cents(price) if price.strip() else None
        minutes = int(duration_min) if duration_min.strip() else service.DURATION_MIN
    except ValueError:
        return _page(
            request, db, period, error="Revisa el precio y los minutos.", form=form, status=422
        )
    try:
        cls = service.create_extra(db, day, start_time, minutes, cents)
    except service.FlowError as exc:
        return _page(request, db, period, error=str(exc), form=form, status=422)
    return _back("/flow", service.period_of(cls.date), f"c-{cls.id}", "nueva")


@write.post("/clases/{class_id}/quitar")
def remove_class(request: Request, db: DbSession, user: CurrentUser, class_id: int) -> Response:
    try:
        cls = quitar.remove_class(db, class_id)
    except service.FlowError as exc:
        return _page(request, db, service.period_of(clock.today()), error=str(exc), status=422)
    audit.record(db, user.id, AuditAction.CLASS_CANCELLED, AuditTarget.CLASS, class_id, _when(cls))
    return _back("/flow", service.period_of(cls.date), "clases", "quitada")


@write.post("/clases/{class_id}/recuperar")
def restore_class(db: DbSession, user: CurrentUser, class_id: int) -> Response:
    try:
        cls = quitar.restore_class(db, class_id)
    except service.FlowError:
        return RedirectResponse("/clases-quitadas", status_code=303)
    audit.record(db, user.id, AuditAction.CLASS_RESTORED, AuditTarget.CLASS, class_id, _when(cls))
    return _back("/flow", service.period_of(cls.date), f"c-{cls.id}", "recuperada")


def _when(cls: FlowClass) -> str:
    return f"Flow {cls.date:%d/%m} {cls.start_time:%H:%M}"


@write.post("/clases/{class_id}/estado")
def set_status(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    class_id: int,
    estado: Annotated[FlowStatus, Form()],
    volver: Annotated[str, Form()] = "/flow",
) -> Response:
    try:
        cls = service.set_status(db, class_id, estado)
    except service.FlowError as exc:
        return _page(request, db, service.period_of(clock.today()), error=str(exc), status=422)
    volver = volver if volver in SAFE_RETURNS else "/flow"
    return _back(volver, service.period_of(cls.date), f"c-{cls.id}")


@write.post("/clases/{class_id}")
def edit_class(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    class_id: int,
    start_time: Annotated[time, Form()],
    price: Annotated[str, Form()],
) -> Response:
    try:
        cls = service.edit_class(db, class_id, start_time, to_cents(price))
    except (service.FlowError, ValueError) as exc:
        msg = str(exc) if isinstance(exc, service.FlowError) else "Ese precio no es válido."
        return _page(request, db, service.period_of(clock.today()), error=msg, status=422)
    return _back("/flow", service.period_of(cls.date), f"c-{cls.id}", "editada")


@write.post("/pagos")
def record_payment(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    periodo: Annotated[str, Form()],
    paid_on: Annotated[date, Form()],
    amount: Annotated[str, Form()],
    volver: Annotated[str, Form()] = "/flow",
) -> Response:
    period = service.parse_period(periodo) or service.period_of(clock.today())
    try:
        service.record_payment(db, period, paid_on, to_cents(amount))
    except (service.FlowError, ValueError) as exc:
        msg = str(exc) if isinstance(exc, service.FlowError) else "Esa cantidad no es válida."
        return _page(request, db, period, error=msg, status=422)
    return _back("/dinero" if volver == "/dinero" else "/flow", period, "corte", "pago")


@write.post("/pagos/{payment_id}/borrar")
def delete_payment(request: Request, db: DbSession, user: CurrentUser, payment_id: int) -> Response:
    try:
        payment = service.delete_payment(db, payment_id)
    except service.FlowError as exc:
        return _page(request, db, service.period_of(clock.today()), error=str(exc), status=422)
    return _back("/flow", payment.period, "corte", "borrado")
