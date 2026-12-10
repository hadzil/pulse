from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.db import get_db
from app.security import check_csrf, csrf_token
from app.services import Pulse, RuleError

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).resolve().parents[1] / "templates")


def utc_input(value):
    if value is None:
        return ""
    return value.replace(tzinfo=value.tzinfo or timezone.utc).astimezone(
        timezone.utc
    ).strftime("%Y-%m-%dT%H:%M")


templates.env.filters["utc_input"] = utc_input


def service(request: Request, db=Depends(get_db)):
    return Pulse(db, request.app.state.analytics)


def verify_form(request: Request, csrf: Annotated[str, Form()]):
    check_csrf(request, csrf)


Service = Annotated[Pulse, Depends(service)]
FormToken = Depends(verify_form)


def render(request, template, **context):
    return templates.TemplateResponse(
        request, template, {"csrf": csrf_token(request), **context}
    )


def redirect(path):
    return RedirectResponse(path, status_code=303)


@router.get("/login")
@router.get("/register")
def auth_form(request: Request):
    return render(request, "auth.html", register=request.url.path == "/register")


@router.post("/register", dependencies=[FormToken])
def register(request: Request, pulse: Service, email: Annotated[str, Form()],
             password: Annotated[str, Form()]):
    user_id = pulse.register(email, password)
    request.session.clear()
    request.session["user_id"] = user_id
    return redirect("/")


@router.post("/login", dependencies=[FormToken])
def login(request: Request, pulse: Service, email: Annotated[str, Form()],
          password: Annotated[str, Form()]):
    user_id = pulse.login(email, password)
    request.session.clear()
    request.session["user_id"] = user_id
    return redirect("/")


@router.post("/logout", dependencies=[FormToken])
def logout(request: Request):
    request.session.clear()
    return redirect("/login")


@router.get("/")
def index(request: Request, pulse: Service):
    user = pulse.actor(request.session.get("user_id"))
    return render(request, "index.html", user=user, lists=pulse.lists(user.id))


@router.post("/lists", dependencies=[FormToken])
def create_list(request: Request, pulse: Service, title: Annotated[str, Form()]):
    list_id = pulse.create_list(request.session.get("user_id"), title)
    return redirect(f"/lists/{list_id}")


@router.get("/lists/{list_id}")
def list_detail(list_id: int, request: Request, pulse: Service):
    user = pulse.actor(request.session.get("user_id"))
    todo_list, tasks = pulse.view_list(user.id, list_id)
    owner = todo_list.owner_id == user.id
    recipients = pulse.sharing_recipients(user.id, list_id) if owner else []
    share_confirmed = owner and request.session.get("shared_list_id") == list_id
    if share_confirmed:
        request.session.pop("shared_list_id")
    return render(
        request, "list.html", user=user, todo_list=todo_list, tasks=tasks,
        recipients=recipients, share_confirmed=share_confirmed,
    )


@router.post("/lists/{list_id}/tasks", dependencies=[FormToken])
def add_task(list_id: int, request: Request, pulse: Service,
             title: Annotated[str, Form()], due_date: Annotated[str, Form()] = ""):
    try:
        parsed_date = date.fromisoformat(due_date) if due_date else None
    except ValueError as exc:
        raise RuleError("Enter a valid due date.") from exc
    pulse.add_task(request.session.get("user_id"), list_id, title, parsed_date)
    return redirect(f"/lists/{list_id}")


@router.post("/lists/{list_id}/tasks/{task_id}/complete", dependencies=[FormToken])
def complete_task(list_id: int, task_id: int, request: Request, pulse: Service):
    pulse.complete_task(request.session.get("user_id"), list_id, task_id)
    return redirect(f"/lists/{list_id}")


@router.post("/lists/{list_id}/tasks/{task_id}/reminder", dependencies=[FormToken])
def set_reminder(list_id: int, task_id: int, request: Request, pulse: Service,
                 reminder_at: Annotated[str, Form()] = ""):
    try:
        parsed_time = datetime.fromisoformat(reminder_at) if reminder_at else None
    except ValueError as exc:
        raise RuleError("Enter a valid reminder time.") from exc
    if parsed_time is not None and parsed_time.tzinfo is None:
        parsed_time = parsed_time.replace(tzinfo=timezone.utc)
    pulse.set_reminder(request.session.get("user_id"), list_id, task_id, parsed_time)
    return redirect(f"/lists/{list_id}")


@router.post("/lists/{list_id}/share", dependencies=[FormToken])
def share_list(list_id: int, request: Request, pulse: Service,
               email: Annotated[str, Form()]):
    pulse.share(request.session.get("user_id"), list_id, email)
    request.session["shared_list_id"] = list_id
    return redirect(f"/lists/{list_id}")


@router.post("/upgrade", dependencies=[FormToken])
def upgrade(request: Request, pulse: Service):
    pulse.upgrade(request.session.get("user_id"))
    return redirect("/")
