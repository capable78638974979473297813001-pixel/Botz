"""Web UI and JSON API: auth, desk pages, and conversations."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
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
from botz.domain import (
    AuthError,
    DuplicateUserError,
    NotFoundError,
    PlanLimitError,
    User,
)
from botz.pages import HELP, HELP_BY_SLUG, PRIVACY, TERMS
from botz.plans import (
    PLAN_ORDER,
    PLANS,
    can_choose_any_model,
    get_plan,
    models_for_user,
    plan_payload,
    user_public,
)
from botz import store

ROOT = Path(__file__).parent
templates = Jinja2Templates(directory=str(ROOT / "templates"))

app = FastAPI(title="Botz", version="0.8.0")
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")

PUBLIC_LINKS = (
    ("/", "Home"),
    ("/plans", "Plans"),
    ("/help", "Help"),
    ("/privacy", "Privacy"),
    ("/terms", "Terms"),
    ("/contact", "Contact"),
    ("/status", "Status"),
)

DESK_LINKS = (
    ("/", "Chat"),
    ("/conversations", "Conversations"),
    ("/archive", "Archive"),
    ("/search", "Search"),
    ("/usage", "Usage"),
    ("/billing", "Billing"),
    ("/models", "Models"),
    ("/settings", "Settings"),
    ("/account", "Account"),
    ("/notices", "Notices"),
    ("/help", "Help"),
)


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


class SettingsIn(BaseModel):
    display_name: str | None = None
    default_model: str | None = None
    voice_input: bool | None = None
    speak_replies: bool | None = None


class EmailIn(BaseModel):
    email: str
    password: str


class PasswordIn(BaseModel):
    password: str
    new_password: str = Field(min_length=8)


class TitleIn(BaseModel):
    title: str = ""


class CustomModelIn(BaseModel):
    model_id: str
    label: str = ""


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
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return ""
    return f"{dt.day} {dt.strftime('%b')}"


def _long_when(iso: str) -> str:
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    return f"{dt.day} {dt.strftime('%b %Y, %H:%M')} UTC"


templates.env.filters["when"] = _short_when
templates.env.filters["whenlong"] = _long_when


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
        "archived_at": convo.archived_at,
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


def _slips(conversations, active_id: str | None) -> list[dict]:
    return [
        {
            **_convo_payload(item),
            "active": item.id == active_id,
        }
        for item in conversations
    ]


def _usage_bits(user: User) -> dict:
    plan = get_plan(user.plan)
    used = store.count_user_messages_this_month(user.id)
    return {
        "messages_this_month": used,
        "max_monthly_messages": plan.max_monthly_builds,
        "messages_all": store.count_user_messages(user.id),
        "via": store.usage_by_via(user.id),
    }


def _base_ctx(request: Request, user: User | None, **extra):
    ctx = {
        "request": request,
        "user": user,
        "error": request.query_params.get("error"),
        "notice": request.query_params.get("notice"),
        "plans": [PLANS[pid] for pid in PLAN_ORDER],
        "public_links": PUBLIC_LINKS,
        "desk_links": DESK_LINKS,
        "here": request.url.path,
    }
    ctx.update(extra)
    return ctx


def _desk_ctx(request: Request, user: User, nav: str = "", **extra):
    settings = store.get_settings(user.id)
    plan = get_plan(user.plan)
    active = store.list_conversations(user.id, archived=False)
    convo = extra.get("conversation")
    active_id = convo.id if convo is not None else None
    ctx = {
        "nav": nav or request.url.path,
        "plan": plan,
        "settings": settings,
        "slips": _slips(active, active_id),
        "unread": store.unread_notice_count(user.id),
        "usage": _usage_bits(user),
        "models": models_for_user(user),
    }
    ctx.update(extra)
    return _base_ctx(request, user, **ctx)


def _chat_ctx(request: Request, user: User, conversation_id: str | None = None, **extra):
    try:
        bundle = thread_for(user, conversation_id)
    except NotFoundError:
        bundle = thread_for(user)
    convo = bundle["conversation"]
    plan = get_plan(user.plan)
    return _desk_ctx(
        request,
        user,
        nav="/",
        plan=plan,
        conversation=convo,
        messages=bundle["messages"],
        slips=_slips(bundle["conversations"], convo.id),
        default_model=convo.model_id or DEFAULT_MODEL,
        can_choose_any_model=can_choose_any_model(plan),
        **extra,
    )


def _page(request: Request, user: User, template: str, nav: str, **extra):
    return templates.TemplateResponse(
        request, template, _desk_ctx(request, user, nav=nav, **extra)
    )


def _public(request: Request, template: str, user: User | None = None, **extra):
    return templates.TemplateResponse(
        request, template, _base_ctx(request, user, **extra)
    )


def _signup_user(email: str, password: str, plan_id: str) -> User:
    cleaned = validate_credentials(email, password)
    plan = get_plan(plan_id)
    return store.create_user(cleaned, hash_password(password), plan.id)


def _chat_url(conversation_id: str) -> str:
    return f"/?c={quote(conversation_id)}"


def _need_user(request: Request):
    user = _optional_user(request)
    if user is None:
        return None, RedirectResponse("/signin", status_code=303)
    return user, None


def _confirm_password(user: User, password: str) -> None:
    if not verify_password(password, user.password_hash):
        raise AuthError("Password does not match.")


# --- JSON API -------------------------------------------------------------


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
    settings = store.get_settings(user.id)
    return {
        **user_public(user),
        "display_name": settings.display_name,
        "default_model": settings.default_model,
        "settings": {
            "display_name": settings.display_name,
            "default_model": settings.default_model,
            "voice_input": settings.voice_input,
            "speak_replies": settings.speak_replies,
        },
        "usage": _usage_bits(user),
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


@app.post("/api/me/settings")
def api_settings(request: Request, body: SettingsIn) -> dict:
    try:
        user = _require_user(request)
        settings = store.update_settings(
            user.id,
            display_name=body.display_name,
            default_model=body.default_model,
            voice_input=body.voice_input,
            speak_replies=body.speak_replies,
        )
    except (AuthError, ValueError, NotFoundError) as exc:
        raise _http_error(exc) from exc
    return {
        "display_name": settings.display_name,
        "default_model": settings.default_model,
        "voice_input": settings.voice_input,
        "speak_replies": settings.speak_replies,
    }


@app.post("/api/me/email")
def api_email(request: Request, body: EmailIn, response: Response) -> dict:
    try:
        user = _require_user(request)
        _confirm_password(user, body.password)
        email = validate_credentials(body.email, body.password)
        updated = store.set_user_email(user.id, email)
    except (AuthError, DuplicateUserError, ValueError, NotFoundError) as exc:
        raise _http_error(exc) from exc
    set_session_cookie(response, updated.id, email=updated.email, plan=updated.plan)
    return user_public(updated)


@app.post("/api/me/password")
def api_password(request: Request, body: PasswordIn) -> dict:
    try:
        user = _require_user(request)
        _confirm_password(user, body.password)
        validate_credentials(user.email, body.new_password)
        store.set_user_password(user.id, hash_password(body.new_password))
    except (AuthError, ValueError, NotFoundError) as exc:
        raise _http_error(exc) from exc
    return {"ok": True}


@app.delete("/api/me")
def api_delete_me(request: Request, body: PasswordIn, response: Response) -> dict:
    try:
        user = _require_user(request)
        _confirm_password(user, body.password)
        store.delete_user(user.id)
    except (AuthError, ValueError, NotFoundError) as exc:
        raise _http_error(exc) from exc
    clear_session_cookie(response)
    return {"ok": True}


@app.get("/api/models")
def api_models(request: Request) -> dict:
    try:
        user = _require_user(request)
    except AuthError as exc:
        raise _http_error(exc) from exc
    plan = get_plan(user.plan)
    return {
        "default": DEFAULT_MODEL,
        "models": models_for_user(user),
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


@app.post("/api/chat/{conversation_id}/title")
def api_rename(request: Request, conversation_id: str, body: TitleIn) -> dict:
    try:
        user = _require_user(request)
        store.get_conversation_for_user(conversation_id, user.id)
        convo = store.set_conversation_title(conversation_id, body.title)
    except (AuthError, NotFoundError, ValueError) as exc:
        raise _http_error(exc) from exc
    return _convo_payload(convo)


@app.get("/api/usage")
def api_usage(request: Request) -> dict:
    try:
        user = _require_user(request)
    except AuthError as exc:
        raise _http_error(exc) from exc
    return {
        **_usage_bits(user),
        "conversations": store.usage_by_conversation(user.id),
        "models": store.usage_by_model(user.id),
    }


@app.get("/api/invoices")
def api_invoices(request: Request) -> dict:
    try:
        user = _require_user(request)
    except AuthError as exc:
        raise _http_error(exc) from exc
    return {
        "invoices": [
            {
                "id": item.id,
                "plan": item.plan,
                "amount_usd": item.amount_usd,
                "period": item.period,
                "note": item.note,
                "created_at": item.created_at,
            }
            for item in store.list_invoices(user.id)
        ]
    }


@app.get("/api/search")
def api_search(request: Request, q: str = "") -> dict:
    try:
        user = _require_user(request)
    except AuthError as exc:
        raise _http_error(exc) from exc
    return {"q": q, "results": store.search_messages(user.id, q)}


@app.get("/api/export")
def api_export(request: Request):
    try:
        user = _require_user(request)
        payload = store.export_account(user.id)
    except (AuthError, NotFoundError) as exc:
        raise _http_error(exc) from exc
    return JSONResponse(
        payload,
        headers={
            "content-disposition": f'attachment; filename="botz-{user.id}.json"'
        },
    )


# --- Public HTML ----------------------------------------------------------


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    user = _optional_user(request)
    if user is None:
        return _public(request, "landing.html")
    return templates.TemplateResponse(
        request,
        "chat.html",
        _chat_ctx(request, user, request.query_params.get("c")),
    )


@app.get("/c/{conversation_id}", response_class=HTMLResponse)
def chat_by_id(request: Request, conversation_id: str):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    return templates.TemplateResponse(
        request, "chat.html", _chat_ctx(request, user, conversation_id)
    )


@app.get("/pricing", response_class=HTMLResponse)
@app.get("/plans", response_class=HTMLResponse)
def pricing_page(request: Request):
    user = _optional_user(request)
    return _public(
        request,
        "pricing.html",
        user,
        current_plan=user.plan if user else None,
    )


@app.get("/signin", response_class=HTMLResponse)
def signin_page(request: Request):
    if _optional_user(request):
        return RedirectResponse("/", status_code=303)
    return _public(request, "auth.html", mode="signin")


@app.get("/signup", response_class=HTMLResponse)
def signup_page(request: Request):
    if _optional_user(request):
        return RedirectResponse("/", status_code=303)
    return _public(request, "auth.html", mode="signup")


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


@app.get("/forgot", response_class=HTMLResponse)
def forgot_page(request: Request):
    if _optional_user(request):
        return RedirectResponse("/", status_code=303)
    return _public(request, "forgot.html", reset_url="")


@app.post("/forgot")
def forgot_form(request: Request, email: str = Form()):
    cleaned = (email or "").strip().lower()
    token = store.create_reset_token(cleaned) if cleaned else None
    reset_url = f"/reset/{token}" if token else ""
    return _public(
        request,
        "forgot.html",
        reset_url=reset_url,
        emailed=cleaned,
        notice="If that account is here, the reset page is below.",
    )


@app.get("/reset/{token}", response_class=HTMLResponse)
def reset_page(request: Request, token: str):
    return _public(request, "reset.html", token=token)


@app.post("/reset/{token}")
def reset_form(token: str, password: str = Form()):
    try:
        validate_credentials("reset@example.com", password)
        store.use_reset_token(token, hash_password(password))
    except (ValueError, NotFoundError) as exc:
        return _redirect_error(f"/reset/{token}", exc)
    return RedirectResponse("/signin?notice=" + quote("Password updated."), status_code=303)


@app.get("/help", response_class=HTMLResponse)
def help_index(request: Request):
    user = _optional_user(request)
    if user:
        return _page(request, user, "help.html", "/help", article=None, articles=HELP)
    return _public(request, "help.html", user, article=None, articles=HELP)


@app.get("/help/{slug}", response_class=HTMLResponse)
def help_article(request: Request, slug: str):
    article = HELP_BY_SLUG.get(slug)
    if article is None:
        raise HTTPException(status_code=404, detail="No such help page.")
    user = _optional_user(request)
    if user:
        return _page(
            request, user, "help.html", "/help", article=article, articles=HELP
        )
    return _public(request, "help.html", user, article=article, articles=HELP)


@app.get("/privacy", response_class=HTMLResponse)
def privacy_page(request: Request):
    user = _optional_user(request)
    if user:
        return _page(request, user, "legal.html", "/help", heading="Privacy", paragraphs=PRIVACY)
    return _public(request, "legal.html", user, heading="Privacy", paragraphs=PRIVACY)


@app.get("/terms", response_class=HTMLResponse)
def terms_page(request: Request):
    user = _optional_user(request)
    if user:
        return _page(request, user, "legal.html", "/help", heading="Terms", paragraphs=TERMS)
    return _public(request, "legal.html", user, heading="Terms", paragraphs=TERMS)


@app.get("/contact", response_class=HTMLResponse)
def contact_page(request: Request):
    user = _optional_user(request)
    if user:
        return _page(request, user, "contact.html", "/help", sent=False)
    return _public(request, "contact.html", user, sent=False)


@app.post("/contact")
def contact_form(request: Request, email: str = Form(), body: str = Form()):
    try:
        store.add_contact(email, body)
    except ValueError as exc:
        return _redirect_error("/contact", exc)
    user = _optional_user(request)
    if user:
        return _page(request, user, "contact.html", "/help", sent=True)
    return _public(request, "contact.html", user, sent=True)


@app.get("/status", response_class=HTMLResponse)
def status_page(request: Request):
    user = _optional_user(request)
    stamp = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    ctx = {
        "heading": "Status",
        "host_ok": True,
        "stamp": stamp,
    }
    if user:
        return _page(request, user, "status.html", "/help", **ctx)
    return _public(request, "status.html", user, **ctx)


# --- Signed-in desk -------------------------------------------------------


@app.post("/plan")
def choose_plan_form(request: Request, plan: str = Form()):
    user = _optional_user(request)
    if user is None:
        return RedirectResponse("/signin", status_code=303)
    try:
        chosen = get_plan(plan)
        store.set_user_plan(user.id, chosen.id)
    except ValueError as exc:
        return _redirect_error("/billing/plans", exc)
    return RedirectResponse("/billing", status_code=303)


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


@app.get("/conversations", response_class=HTMLResponse)
def conversations_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    rows = []
    for item in store.list_conversations(user.id, archived=False):
        rows.append(
            {
                **_convo_payload(item),
                "messages": store.count_messages(item.id),
            }
        )
    return _page(request, user, "conversations.html", "/conversations", rows=rows, archived=False)


@app.get("/archive", response_class=HTMLResponse)
def archive_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    rows = []
    for item in store.list_conversations(user.id, archived=True):
        rows.append(
            {
                **_convo_payload(item),
                "messages": store.count_messages(item.id),
            }
        )
    return _page(request, user, "conversations.html", "/archive", rows=rows, archived=True)


@app.post("/conversations/new")
def conversations_new(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    result = start_thread(user)
    return RedirectResponse(_chat_url(result["conversation"].id), status_code=303)


@app.post("/conversations/{conversation_id}/rename")
def conversations_rename(
    request: Request, conversation_id: str, title: str = Form()
):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    try:
        store.get_conversation_for_user(conversation_id, user.id)
        store.set_conversation_title(conversation_id, title)
    except (NotFoundError, ValueError) as exc:
        return _redirect_error("/conversations", exc)
    return RedirectResponse("/conversations", status_code=303)


@app.post("/conversations/{conversation_id}/archive")
def conversations_archive(request: Request, conversation_id: str):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    try:
        store.get_conversation_for_user(conversation_id, user.id)
        store.archive_conversation(conversation_id, archived=True)
    except NotFoundError as exc:
        return _redirect_error("/conversations", exc)
    return RedirectResponse("/conversations", status_code=303)


@app.post("/conversations/{conversation_id}/restore")
def conversations_restore(request: Request, conversation_id: str):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    try:
        store.get_conversation_for_user(conversation_id, user.id)
        store.archive_conversation(conversation_id, archived=False)
    except NotFoundError as exc:
        return _redirect_error("/archive", exc)
    return RedirectResponse("/archive", status_code=303)


@app.post("/conversations/{conversation_id}/delete")
def conversations_delete(request: Request, conversation_id: str):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    try:
        store.delete_conversation(conversation_id, user.id)
    except NotFoundError as exc:
        return _redirect_error("/conversations", exc)
    return RedirectResponse("/conversations", status_code=303)


@app.get("/search", response_class=HTMLResponse)
def search_page(request: Request, q: str = ""):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    results = store.search_messages(user.id, q) if q.strip() else []
    return _page(request, user, "search.html", "/search", q=q, results=results)


@app.get("/account", response_class=HTMLResponse)
def account_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    settings = store.get_settings(user.id)
    return _page(
        request,
        user,
        "account.html",
        "/account",
        settings=settings,
        thread_count=len(store.list_conversations(user.id, archived=None)),
    )


@app.get("/account/email", response_class=HTMLResponse)
def account_email_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    return _page(request, user, "account_email.html", "/account")


@app.post("/account/email")
def account_email_form(
    request: Request, email: str = Form(), password: str = Form()
):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    try:
        _confirm_password(user, password)
        cleaned = validate_credentials(email, password)
        updated = store.set_user_email(user.id, cleaned)
    except (AuthError, DuplicateUserError, ValueError) as exc:
        return _redirect_error("/account/email", exc)
    response = RedirectResponse("/account", status_code=303)
    set_session_cookie(response, updated.id, email=updated.email, plan=updated.plan)
    return response


@app.get("/account/password", response_class=HTMLResponse)
def account_password_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    return _page(request, user, "account_password.html", "/account")


@app.post("/account/password")
def account_password_form(
    request: Request, password: str = Form(), new_password: str = Form()
):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    try:
        _confirm_password(user, password)
        validate_credentials(user.email, new_password)
        store.set_user_password(user.id, hash_password(new_password))
    except (AuthError, ValueError) as exc:
        return _redirect_error("/account/password", exc)
    return RedirectResponse("/account", status_code=303)


@app.post("/account/name")
def account_name_form(request: Request, display_name: str = Form(default="")):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    store.update_settings(user.id, display_name=display_name)
    return RedirectResponse("/account", status_code=303)


@app.get("/account/session", response_class=HTMLResponse)
def account_session_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    return _page(request, user, "account_session.html", "/account")


@app.get("/account/export")
def account_export(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    payload = store.export_account(user.id)
    return JSONResponse(
        payload,
        headers={
            "content-disposition": f'attachment; filename="botz-{user.id}.json"'
        },
    )


@app.get("/account/delete", response_class=HTMLResponse)
def account_delete_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    return _page(request, user, "account_delete.html", "/account")


@app.post("/account/delete")
def account_delete_form(request: Request, password: str = Form()):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    try:
        _confirm_password(user, password)
        store.delete_user(user.id)
    except AuthError as exc:
        return _redirect_error("/account/delete", exc)
    response = RedirectResponse("/", status_code=303)
    clear_session_cookie(response)
    return response


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    return _page(request, user, "settings.html", "/settings")


@app.get("/settings/model", response_class=HTMLResponse)
def settings_model_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    return _page(request, user, "settings_model.html", "/settings")


@app.post("/settings/model")
def settings_model_form(request: Request, default_model: str = Form()):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    store.update_settings(user.id, default_model=default_model)
    return RedirectResponse("/settings/model", status_code=303)


@app.get("/settings/voice", response_class=HTMLResponse)
def settings_voice_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    return _page(request, user, "settings_voice.html", "/settings")


@app.post("/settings/voice")
def settings_voice_form(
    request: Request,
    voice_input: str = Form(default=""),
    speak_replies: str = Form(default=""),
):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    store.update_settings(
        user.id,
        voice_input=voice_input == "on",
        speak_replies=speak_replies == "on",
    )
    return RedirectResponse("/settings/voice", status_code=303)


@app.get("/models", response_class=HTMLResponse)
def models_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    return _page(
        request,
        user,
        "models.html",
        "/models",
        custom=store.list_custom_models(user.id),
    )


@app.get("/models/custom", response_class=HTMLResponse)
def models_custom_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    return _page(
        request,
        user,
        "models_custom.html",
        "/models",
        custom=store.list_custom_models(user.id),
    )


@app.post("/models/custom")
def models_custom_form(
    request: Request, model_id: str = Form(), label: str = Form(default="")
):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    try:
        store.add_custom_model(user.id, model_id, label)
    except ValueError as exc:
        return _redirect_error("/models/custom", exc)
    return RedirectResponse("/models/custom", status_code=303)


@app.post("/models/custom/{row_id}/delete")
def models_custom_delete(request: Request, row_id: str):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    try:
        store.delete_custom_model(row_id, user.id)
    except NotFoundError as exc:
        return _redirect_error("/models/custom", exc)
    return RedirectResponse("/models/custom", status_code=303)


@app.get("/billing", response_class=HTMLResponse)
def billing_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    invoices = store.list_invoices(user.id)
    return _page(
        request,
        user,
        "billing.html",
        "/billing",
        invoices=invoices[:6],
        invoice_count=len(invoices),
    )


@app.get("/billing/plans", response_class=HTMLResponse)
def billing_plans_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    return _page(
        request,
        user,
        "pricing.html",
        "/billing",
        current_plan=user.plan,
        desk=True,
    )


@app.get("/billing/invoices", response_class=HTMLResponse)
def invoices_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    return _page(
        request,
        user,
        "invoices.html",
        "/billing",
        invoices=store.list_invoices(user.id),
    )


@app.get("/billing/invoices/{invoice_id}", response_class=HTMLResponse)
def invoice_page(request: Request, invoice_id: str):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    try:
        invoice = store.get_invoice_for_user(invoice_id, user.id)
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    return _page(request, user, "invoice.html", "/billing", invoice=invoice)


@app.get("/usage", response_class=HTMLResponse)
def usage_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    return _page(
        request,
        user,
        "usage.html",
        "/usage",
        by_convo=store.usage_by_conversation(user.id)[:12],
        by_model=store.usage_by_model(user.id),
    )


@app.get("/usage/conversations", response_class=HTMLResponse)
def usage_conversations_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    return _page(
        request,
        user,
        "usage_conversations.html",
        "/usage",
        rows=store.usage_by_conversation(user.id),
    )


@app.get("/usage/models", response_class=HTMLResponse)
def usage_models_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    return _page(
        request,
        user,
        "usage_models.html",
        "/usage",
        rows=store.usage_by_model(user.id),
    )


@app.get("/notices", response_class=HTMLResponse)
def notices_page(request: Request):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    return _page(
        request, user, "notices.html", "/notices", notices=store.list_notices(user.id)
    )


@app.get("/notices/{notice_id}", response_class=HTMLResponse)
def notice_page(request: Request, notice_id: str):
    user, bounced = _need_user(request)
    if bounced:
        return bounced
    try:
        item = store.mark_notice_read(notice_id, user.id)
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Notice not found.")
    return _page(request, user, "notice.html", "/notices", item=item)
