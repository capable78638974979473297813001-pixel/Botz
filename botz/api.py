"""Web UI and JSON API: auth, plans, and Botz conversations."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from botz.auth import (
    SESSION_COOKIE,
    clear_session_cookie,
    hash_password,
    read_session_fields,
    set_session_cookie,
    validate_credentials,
    verify_password,
)
from botz.chat import start_thread, talk, thread_for
from botz.config import DEFAULT_MODEL, ConfigError
from botz.domain import AuthError, DuplicateUserError, NotFoundError, PlanLimitError, User
from botz.plans import (
    PLAN_ORDER,
    PLANS,
    can_choose_any_model,
    get_plan,
    models_for_plan,
    plan_payload,
    user_public,
)
from botz import store

ROOT = Path(__file__).parent
templates = Jinja2Templates(directory=str(ROOT / "templates"))

app = FastAPI(title="Botz", version="0.7.0")
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")


class SignupIn(BaseModel):
    email: str = Field(min_length=3)
    password: str = Field(min_length=8)
    plan: str = Field(min_length=1)


class SigninIn(BaseModel):
    email: str
    password: str


class PlanIn(BaseModel):
    plan: str


class ChatIn(BaseModel):
    content: str = Field(min_length=1)
    via: str = "type"
    model_id: str | None = None
    conversation_id: str | None = None


class NewChatIn(BaseModel):
    model_id: str | None = None


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, DuplicateUserError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, NotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, AuthError):
        return HTTPException(status_code=401, detail=str(exc))
    if isinstance(exc, PlanLimitError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, ConfigError):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    raise exc


def _optional_user(request: Request) -> User | None:
    fields = read_session_fields(request.cookies.get(SESSION_COOKIE))
    if not fields:
        return None
    try:
        return store.get_user(fields["id"])
    except NotFoundError:
        email = (fields.get("email") or "").strip()
        if not email:
            return None
        try:
            plan = get_plan(fields.get("plan") or "starter")
        except ValueError:
            plan = get_plan("starter")
        return store.rehydrate_user(fields["id"], email, plan.id)


def _require_user(request: Request) -> User:
    user = _optional_user(request)
    if user is None:
        raise AuthError("Sign in required.")
    return user


def _redirect_error(path: str, exc: Exception) -> RedirectResponse:
    return RedirectResponse(f"{path}?error={quote(str(exc))}", status_code=303)


def _short_when(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return ""
    return f"{dt.day} {dt.strftime('%b')}"


def _msg_payload(msg) -> dict:
    return {
        "id": msg.id,
        "role": msg.role,
        "content": msg.content,
        "via": msg.via,
        "created_at": msg.created_at,
    }


def _convo_payload(convo) -> dict:
    return {
        "id": convo.id,
        "title": convo.title,
        "model_id": convo.model_id,
        "created_at": convo.created_at,
        "updated_at": convo.updated_at,
        "when": _short_when(convo.updated_at),
    }


def _thread_payload(user: User, conversation_id: str | None = None) -> dict:
    bundle = thread_for(user, conversation_id)
    convo = bundle["conversation"]
    plan = get_plan(user.plan)
    return {
        "conversation_id": convo.id,
        "model_id": convo.model_id,
        "title": convo.title,
        "messages": [_msg_payload(item) for item in bundle["messages"]],
        "conversations": [_convo_payload(item) for item in bundle["conversations"]],
        "usage": {
            "messages_this_month": store.count_user_messages_this_month(user.id),
            "max_monthly_messages": plan.max_monthly_builds,
        },
    }


def _slips(conversations, active_id: str) -> list[dict]:
    return [
        {
            **_convo_payload(item),
            "active": item.id == active_id,
        }
        for item in conversations
    ]


def _base_ctx(request: Request, user: User | None, **extra):
    ctx = {
        "request": request,
        "user": user,
        "error": request.query_params.get("error"),
        "plans": [PLANS[pid] for pid in PLAN_ORDER],
    }
    ctx.update(extra)
    return ctx


def _chat_ctx(request: Request, user: User, conversation_id: str | None = None, **extra):
    try:
        bundle = thread_for(user, conversation_id)
    except NotFoundError:
        bundle = thread_for(user)
    plan = get_plan(user.plan)
    convo = bundle["conversation"]
    return _base_ctx(
        request,
        user,
        plan=plan,
        conversation=convo,
        messages=bundle["messages"],
        slips=_slips(bundle["conversations"], convo.id),
        models=models_for_plan(plan),
        default_model=convo.model_id or DEFAULT_MODEL,
        can_choose_any_model=can_choose_any_model(plan),
        **extra,
    )


def _signup_user(email: str, password: str, plan_id: str) -> User:
    cleaned = validate_credentials(email, password)
    plan = get_plan(plan_id)
    return store.create_user(cleaned, hash_password(password), plan.id)


def _chat_url(conversation_id: str) -> str:
    return f"/?c={quote(conversation_id)}"


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/favicon.ico")
def favicon() -> Response:
    return Response(status_code=204)


@app.get("/api/plans")
def api_plans() -> dict:
    return {
        "plans": [plan_payload(PLANS[pid]) for pid in PLAN_ORDER],
        "payments": "Botz is paid-only. Plans are stored on the user. Payments are not charged in v1.",
    }


@app.post("/api/auth/signup", status_code=201)
def api_signup(body: SignupIn, response: Response) -> dict:
    try:
        user = _signup_user(body.email, body.password, body.plan)
    except (DuplicateUserError, ValueError) as exc:
        raise _http_error(exc) from exc
    set_session_cookie(response, user.id, email=user.email, plan=user.plan)
    return user_public(user)


@app.post("/api/auth/signin")
def api_signin(body: SigninIn, response: Response) -> dict:
    try:
        email = validate_credentials(body.email, body.password)
    except ValueError as exc:
        raise _http_error(exc) from exc
    try:
        user = store.get_user_by_email(email)
    except NotFoundError as exc:
        raise HTTPException(status_code=401, detail="Invalid email or password.") from exc
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    set_session_cookie(response, user.id, email=user.email, plan=user.plan)
    return user_public(user)


@app.post("/api/auth/signout")
def api_signout(response: Response) -> dict:
    clear_session_cookie(response)
    return {"ok": True}


@app.get("/api/me")
def api_me(request: Request) -> dict:
    try:
        user = _require_user(request)
    except AuthError as exc:
        raise _http_error(exc) from exc
    plan = get_plan(user.plan)
    return {
        **user_public(user),
        "usage": {
            "messages_this_month": store.count_user_messages_this_month(user.id),
            "max_monthly_messages": plan.max_monthly_builds,
        },
    }


@app.post("/api/me/plan")
def api_set_plan(request: Request, body: PlanIn) -> dict:
    try:
        user = _require_user(request)
        plan = get_plan(body.plan)
        updated = store.set_user_plan(user.id, plan.id)
    except (AuthError, ValueError, NotFoundError) as exc:
        raise _http_error(exc) from exc
    return user_public(updated)


@app.get("/api/models")
def api_models(request: Request) -> dict:
    try:
        user = _require_user(request)
    except AuthError as exc:
        raise _http_error(exc) from exc
    plan = get_plan(user.plan)
    return {
        "default": DEFAULT_MODEL,
        "models": models_for_plan(plan),
        "can_choose_any_model": can_choose_any_model(plan),
        "note": (
            "Any OpenRouter model id works. Stronger models such as Fable 5.2, "
            "Claude Opus, and o1 cost more than the default (openai/gpt-4o-mini)."
        ),
    }


@app.get("/api/chat")
def api_get_chat(request: Request) -> dict:
    try:
        user = _require_user(request)
    except AuthError as exc:
        raise _http_error(exc) from exc
    return _thread_payload(user)


@app.post("/api/chat")
def api_chat(request: Request, body: ChatIn) -> dict:
    try:
        user = _require_user(request)
        result = talk(
            user,
            body.content,
            via=body.via,
            model_id=body.model_id,
            conversation_id=body.conversation_id,
        )
    except (AuthError, PlanLimitError, ConfigError, ValueError, NotFoundError) as exc:
        raise _http_error(exc) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Model call failed: {exc}") from exc
    convo = result["conversation"]
    return {
        "conversation_id": convo.id,
        "model_id": convo.model_id,
        "title": convo.title,
        "user": _msg_payload(result["user"]),
        "reply": _msg_payload(result["reply"]),
        "messages": [_msg_payload(item) for item in result["messages"]],
        "conversations": [_convo_payload(item) for item in result["conversations"]],
    }


@app.post("/api/chat/new")
def api_new_chat(request: Request, body: NewChatIn = NewChatIn()) -> dict:
    try:
        user = _require_user(request)
        result = start_thread(user, model_id=body.model_id)
    except (AuthError, PlanLimitError, ValueError, NotFoundError) as exc:
        raise _http_error(exc) from exc
    convo = result["conversation"]
    plan = get_plan(user.plan)
    return {
        "conversation_id": convo.id,
        "model_id": convo.model_id,
        "title": convo.title,
        "messages": [_msg_payload(item) for item in result["messages"]],
        "conversations": [_convo_payload(item) for item in result["conversations"]],
        "usage": {
            "messages_this_month": store.count_user_messages_this_month(user.id),
            "max_monthly_messages": plan.max_monthly_builds,
        },
    }


@app.get("/api/chat/{conversation_id}")
def api_get_conversation(request: Request, conversation_id: str) -> dict:
    try:
        user = _require_user(request)
        return _thread_payload(user, conversation_id)
    except (AuthError, NotFoundError) as exc:
        raise _http_error(exc) from exc


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    user = _optional_user(request)
    if user is None:
        return templates.TemplateResponse(
            request, "landing.html", _base_ctx(request, None)
        )
    return templates.TemplateResponse(
        request,
        "chat.html",
        _chat_ctx(request, user, request.query_params.get("c")),
    )


@app.get("/pricing", response_class=HTMLResponse)
def pricing_page(request: Request):
    user = _optional_user(request)
    return templates.TemplateResponse(
        request,
        "pricing.html",
        _base_ctx(request, user, current_plan=user.plan if user else None),
    )


@app.get("/signin", response_class=HTMLResponse)
def signin_page(request: Request):
    if _optional_user(request):
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(
        request, "auth.html", _base_ctx(request, None, mode="signin")
    )


@app.get("/signup", response_class=HTMLResponse)
def signup_page(request: Request):
    if _optional_user(request):
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(
        request,
        "auth.html",
        _base_ctx(request, None, mode="signup"),
    )


@app.post("/signup")
def signup_form(
    email: str = Form(),
    password: str = Form(),
    plan: str = Form(),
):
    try:
        user = _signup_user(email, password, plan)
    except (DuplicateUserError, ValueError) as exc:
        return _redirect_error("/signup", exc)
    response = RedirectResponse("/", status_code=303)
    set_session_cookie(response, user.id, email=user.email, plan=user.plan)
    return response


@app.post("/signin")
def signin_form(email: str = Form(), password: str = Form()):
    try:
        cleaned = validate_credentials(email, password)
        user = store.get_user_by_email(cleaned)
    except (ValueError, NotFoundError) as exc:
        if isinstance(exc, NotFoundError):
            exc = AuthError("Invalid email or password.")
        return _redirect_error("/signin", exc)
    if not verify_password(password, user.password_hash):
        return _redirect_error("/signin", AuthError("Invalid email or password."))
    response = RedirectResponse("/", status_code=303)
    set_session_cookie(response, user.id, email=user.email, plan=user.plan)
    return response


@app.post("/signout")
def signout_form():
    response = RedirectResponse("/", status_code=303)
    clear_session_cookie(response)
    return response


@app.post("/plan")
def choose_plan_form(request: Request, plan: str = Form()):
    user = _optional_user(request)
    if user is None:
        return RedirectResponse("/signin", status_code=303)
    try:
        chosen = get_plan(plan)
        store.set_user_plan(user.id, chosen.id)
    except ValueError as exc:
        return _redirect_error("/pricing", exc)
    return RedirectResponse("/", status_code=303)


@app.post("/another")
def another_form(request: Request, model_id: str = Form(default="")):
    user = _optional_user(request)
    if user is None:
        return RedirectResponse("/signin", status_code=303)
    try:
        result = start_thread(user, model_id=model_id or None)
    except (PlanLimitError, ValueError) as exc:
        return _redirect_error("/", exc)
    return RedirectResponse(_chat_url(result["conversation"].id), status_code=303)


@app.post("/talk")
def talk_form(
    request: Request,
    content: str = Form(),
    via: str = Form(default="type"),
    model_id: str = Form(default=""),
    conversation_id: str = Form(default=""),
):
    user = _optional_user(request)
    if user is None:
        return RedirectResponse("/signin", status_code=303)
    try:
        result = talk(
            user,
            content,
            via=via,
            model_id=model_id or None,
            conversation_id=conversation_id or None,
        )
    except PlanLimitError as exc:
        return _redirect_error("/", exc)
    except ValueError as exc:
        return _redirect_error("/", exc)
    except (ConfigError, Exception):
        return _redirect_error("/", ValueError("Could not reply."))
    return RedirectResponse(_chat_url(result["conversation"].id), status_code=303)
