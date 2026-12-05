"""Web UI and JSON API: auth, plans, and the multi-agent app builder."""

from __future__ import annotations

import json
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
from botz.brand import BRAND_KITS, apply_brand_html, brand_css, kit_by_id, kit_json
from botz.builder import build_app, edit_app, talk_to_crew
from botz.chrome import attention_for, face_for, voice_for
from botz.config import DEFAULT_MODEL, ConfigError
from botz.domain import (
    AuthError,
    DuplicateAgentError,
    DuplicateUserError,
    NotFoundError,
    PlanLimitError,
    User,
)
from botz.graph import run_agent_task
from botz.plans import (
    FULL_ROSTER,
    PLAN_ORDER,
    PLANS,
    assert_can_create_bot,
    assert_model_allowed,
    assert_role_allowed,
    can_choose_any_model,
    get_plan,
    models_for_plan,
    plan_payload,
    user_public,
)
from botz.roles import ROLE_FILES
from botz import store

ROOT = Path(__file__).parent
templates = Jinja2Templates(directory=str(ROOT / "templates"))

app = FastAPI(title="Botz", version="0.5.0")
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


class AgentIn(BaseModel):
    name: str = Field(min_length=1)
    instructions: str = Field(min_length=1)
    model_id: str = Field(default=DEFAULT_MODEL, min_length=1)
    role: str = Field(default="builder", min_length=1)


class TaskIn(BaseModel):
    agent_id: str = Field(min_length=1)
    prompt: str = Field(min_length=1)


class AppIn(BaseModel):
    prompt: str = Field(min_length=1)
    model_id: str | None = None


class TalkIn(BaseModel):
    transcript: str = Field(min_length=1)
    mode: str = "group"


class EditIn(BaseModel):
    prompt: str = Field(min_length=1)


class RewindIn(BaseModel):
    version_id: str = Field(min_length=1)


class BrandIn(BaseModel):
    kit: str = Field(min_length=1)


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, DuplicateAgentError | DuplicateUserError):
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


def _html_user_or_redirect(request: Request) -> User | RedirectResponse:
    user = _optional_user(request)
    if user is None:
        return RedirectResponse("/signin", status_code=303)
    return user


def _redirect_error(path: str, exc: Exception) -> RedirectResponse:
    return RedirectResponse(f"{path}?error={quote(str(exc))}", status_code=303)


def _agent_payload(agent) -> dict:
    return {
        "id": agent.id,
        "user_id": agent.user_id,
        "app_id": agent.app_id,
        "name": agent.name,
        "role": agent.role,
        "instructions": agent.instructions,
        "model_id": agent.model_id,
        "created_at": agent.created_at,
    }


def _task_payload(task) -> dict:
    return {
        "id": task.id,
        "agent_id": task.agent_id,
        "prompt": task.prompt,
        "status": task.status,
        "result": task.result,
        "error": task.error,
        "created_at": task.created_at,
        "completed_at": task.completed_at,
    }


def _app_payload(app_row, user_id: str) -> dict:
    spec = None
    if app_row.spec:
        try:
            spec = json.loads(app_row.spec)
        except json.JSONDecodeError:
            spec = None
    agents = []
    if spec and spec.get("agent_ids"):
        for agent_id in spec["agent_ids"]:
            try:
                agent = store.get_agent(agent_id)
            except NotFoundError:
                continue
            if agent.user_id == user_id:
                agents.append(_agent_payload(agent))
    else:
        agents = [_agent_payload(a) for a in store.list_agents(user_id, app_row.id)]
    return {
        "id": app_row.id,
        "user_id": app_row.user_id,
        "prompt": app_row.prompt,
        "title": app_row.title,
        "model_id": app_row.model_id,
        "status": app_row.status,
        "spec": spec,
        "preview_html": app_row.preview_html,
        "error": app_row.error,
        "created_at": app_row.created_at,
        "completed_at": app_row.completed_at,
        "files": [
            {"path": item.path, "updated_by": item.updated_by, "updated_at": item.updated_at}
            for item in store.list_files(app_row.id)
        ],
        "agents": agents,
    }


def _owned_agent(user: User, agent_id: str):
    agent = store.get_agent(agent_id)
    if agent.user_id != user.id:
        raise NotFoundError(f"Agent {agent_id!r} not found.")
    return agent


def _owned_app(user: User, app_id: str):
    app_row = store.get_app(app_id)
    if app_row.user_id != user.id:
        raise NotFoundError(f"App {app_id!r} not found.")
    return app_row


def _owned_task(user: User, task_id: str):
    task = store.get_task(task_id)
    _owned_agent(user, task.agent_id)
    return task


def _base_ctx(request: Request, user: User | None, **extra):
    ctx = {
        "request": request,
        "user": user,
        "error": request.query_params.get("error"),
        "plans": [PLANS[pid] for pid in PLAN_ORDER],
    }
    ctx.update(extra)
    return ctx


def _studio_ctx(request: Request, user: User, **extra):
    plan = get_plan(user.plan)
    agents = store.list_agents(user.id)
    apps = store.list_apps(user.id)
    tasks = store.list_tasks(user_id=user.id)
    by_agent: dict[str, list] = {}
    for task in tasks:
        by_agent.setdefault(task.agent_id, []).append(task)
    held: dict[str, str] = {}
    busy_ids: set[str] = set()
    for app_row in apps:
        for lock in store.list_file_locks(app_row.id):
            held[lock.holder_id] = lock.path
            if app_row.status == "running":
                busy_ids.add(lock.holder_id)
    roster = []
    for agent in agents:
        roster.append(
            {
                **_agent_payload(agent),
                "face": face_for(agent.id),
                "lock_path": held.get(agent.id),
                "attention": attention_for(
                    by_agent.get(agent.id, []), busy=agent.id in busy_ids
                ),
            }
        )
    groups = []
    for app_row in apps:
        payload = _app_payload(app_row, user.id)
        faces = [face_for(item["id"]) for item in payload["agents"][:6]]
        groups.append(
            {
                "id": app_row.id,
                "title": app_row.title or (app_row.prompt or "")[:40],
                "status": app_row.status,
                "faces": faces,
                "count": len(payload["agents"]),
            }
        )
    return _base_ctx(
        request,
        user,
        plan=plan,
        apps=apps,
        agents=agents,
        roster=roster,
        groups=groups,
        models=models_for_plan(plan),
        default_model=DEFAULT_MODEL,
        can_choose_any_model=can_choose_any_model(plan),
        bot_count=store.count_agents(user.id),
        builds=store.count_apps_this_month(user.id),
        roles=FULL_ROSTER,
        owned_by_role=ROLE_FILES,
        **extra,
    )


def _decorate_crew(crew: dict) -> tuple[dict, dict[str, dict]]:
    faces_by_id: dict[str, dict] = {}
    roster = []
    for agent in crew.get("roster") or []:
        face = face_for(agent["id"])
        faces_by_id[agent["id"]] = face
        roster.append({**agent, "face": face})
    names = {item["id"]: item["name"] for item in roster}
    locks = []
    for lock in crew.get("locks") or []:
        locks.append({**lock, "holder_name": names.get(lock["holder_id"], lock["holder_id"])})
    files = []
    for item in crew.get("files") or []:
        writer = item.get("updated_by")
        files.append({**item, "updated_by": names.get(writer, "") if writer else ""})
    return {**crew, "roster": roster, "locks": locks, "files": files}, faces_by_id


def _signup_user(email: str, password: str, plan_id: str) -> User:
    cleaned = validate_credentials(email, password)
    plan = get_plan(plan_id)
    return store.create_user(cleaned, hash_password(password), plan.id)


# --- health ---


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/favicon.ico")
def favicon() -> Response:
    return Response(status_code=204)


# --- JSON: auth & plans ---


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
            "bots": store.count_agents(user.id),
            "max_bots": plan.max_bots,
            "builds_this_month": store.count_apps_this_month(user.id),
            "max_monthly_builds": plan.max_monthly_builds,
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


# --- JSON: apps, agents, tasks ---


@app.get("/api/apps")
def api_list_apps(request: Request) -> list[dict]:
    try:
        user = _require_user(request)
    except AuthError as exc:
        raise _http_error(exc) from exc
    return [_app_payload(item, user.id) for item in store.list_apps(user.id)]


@app.post("/api/apps", status_code=201)
def api_create_app(request: Request, body: AppIn) -> dict:
    try:
        user = _require_user(request)
        app_row = build_app(user, body.prompt, body.model_id)
    except (
        AuthError,
        PlanLimitError,
        ConfigError,
        ValueError,
        NotFoundError,
    ) as exc:
        raise _http_error(exc) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Model call failed: {exc}") from exc
    return _app_payload(app_row, user.id)


@app.get("/api/apps/{app_id}")
def api_get_app(request: Request, app_id: str) -> dict:
    try:
        user = _require_user(request)
        app_row = _owned_app(user, app_id)
    except (AuthError, NotFoundError) as exc:
        raise _http_error(exc) from exc
    return _app_payload(app_row, user.id)


def _crew_payload(app_row, user: User) -> dict:
    payload = _app_payload(app_row, user.id)
    spec = payload.get("spec") or {}
    locks = store.list_file_locks(app_row.id)
    holders = {lock.holder_id: lock for lock in locks}
    names = {agent["id"]: agent["name"] for agent in payload["agents"]}
    roster = []
    for agent in payload["agents"]:
        lock = holders.get(agent["id"])
        roster.append(
            {
                **agent,
                "badge": agent["role"],
                "lock_path": lock.path if lock else None,
                "working": bool(lock) and app_row.status == "running",
            }
        )
    return {
        **payload,
        "roster": roster,
        "locks": [
            {
                "path": lock.path,
                "holder_id": lock.holder_id,
                "holder_name": names.get(lock.holder_id, lock.holder_id),
                "claimed_at": lock.claimed_at,
            }
            for lock in locks
        ],
        "writes": spec.get("writes") or [],
        "coordination": spec.get("coordination") or [],
        "messages": spec.get("messages") or [],
        "versions": [
            {
                "id": version.id,
                "label": version.label,
                "created_at": version.created_at,
            }
            for version in store.list_versions(app_row.id)
        ],
        "brand": json.loads(app_row.brand_json) if app_row.brand_json else None,
        "brands": list(BRAND_KITS),
        "share_url": f"/s/{app_row.share_token}" if app_row.share_token else None,
        "voice": spec.get("voice") or {"mode": "group"},
    }


@app.get("/api/apps/{app_id}/crew")
def api_crew(request: Request, app_id: str) -> dict:
    try:
        user = _require_user(request)
        app_row = _owned_app(user, app_id)
    except (AuthError, NotFoundError) as exc:
        raise _http_error(exc) from exc
    return _crew_payload(app_row, user)


@app.post("/api/apps/{app_id}/talk")
def api_talk(request: Request, app_id: str, body: TalkIn) -> dict:
    try:
        user = _require_user(request)
        _owned_app(user, app_id)
        if body.mode != "group":
            raise ValueError("Voice chat is a group conversation with every bot at once.")
        result = talk_to_crew(user, app_id, body.transcript)
    except (AuthError, NotFoundError, ValueError) as exc:
        raise _http_error(exc) from exc
    except ConfigError as exc:
        raise _http_error(exc) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Voice call failed: {exc}") from exc
    return result


@app.post("/api/apps/{app_id}/edits")
def api_edit_app(request: Request, app_id: str, body: EditIn) -> dict:
    try:
        user = _require_user(request)
        _owned_app(user, app_id)
        app_row = edit_app(user, app_id, body.prompt)
    except (
        AuthError,
        NotFoundError,
        PlanLimitError,
        ConfigError,
        ValueError,
    ) as exc:
        raise _http_error(exc) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Model call failed: {exc}") from exc
    return _app_payload(app_row, user.id)


@app.post("/api/apps/{app_id}/rewind")
def api_rewind(request: Request, app_id: str, body: RewindIn) -> dict:
    try:
        user = _require_user(request)
        _owned_app(user, app_id)
        restored = store.restore_version(app_id, body.version_id)
    except (AuthError, NotFoundError) as exc:
        raise _http_error(exc) from exc
    return _app_payload(restored, user.id)


@app.post("/api/apps/{app_id}/share")
def api_share(request: Request, app_id: str) -> dict:
    try:
        user = _require_user(request)
        _owned_app(user, app_id)
        app_row = store.enable_share(app_id)
    except (AuthError, NotFoundError) as exc:
        raise _http_error(exc) from exc
    return {"share_url": f"/s/{app_row.share_token}", "token": app_row.share_token}


@app.post("/api/apps/{app_id}/brand")
def api_brand(request: Request, app_id: str, body: BrandIn) -> dict:
    try:
        user = _require_user(request)
        app_row = _owned_app(user, app_id)
        kit = kit_by_id(body.kit)
        html = apply_brand_html(app_row.preview_html or "", kit)
        store.set_brand(app_id, kit_json(kit))
        updated = store.set_app_status(
            app_id,
            app_row.status,
            title=app_row.title,
            spec=app_row.spec,
            preview_html=html,
        )
        store.put_file(app_id, "tokens.css", brand_css(kit), user.id)
    except (AuthError, NotFoundError, ValueError) as exc:
        raise _http_error(exc) from exc
    return _app_payload(updated, user.id)


@app.get("/api/agents")
def api_list_agents(request: Request) -> list[dict]:
    try:
        user = _require_user(request)
    except AuthError as exc:
        raise _http_error(exc) from exc
    return [_agent_payload(agent) for agent in store.list_agents(user.id)]


@app.post("/api/agents", status_code=201)
def api_create_agent(request: Request, body: AgentIn) -> dict:
    try:
        user = _require_user(request)
        plan = get_plan(user.plan)
        role = assert_role_allowed(plan, body.role)
        model_id = assert_model_allowed(plan, body.model_id)
        assert_can_create_bot(plan, store.count_agents(user.id))
        agent = store.create_agent(
            user.id, body.name, body.instructions, model_id, role=role
        )
    except (
        AuthError,
        PlanLimitError,
        DuplicateAgentError,
        ValueError,
        NotFoundError,
    ) as exc:
        raise _http_error(exc) from exc
    return _agent_payload(agent)


@app.get("/api/agents/{agent_id}")
def api_get_agent(request: Request, agent_id: str) -> dict:
    try:
        user = _require_user(request)
        agent = _owned_agent(user, agent_id)
    except (AuthError, NotFoundError) as exc:
        raise _http_error(exc) from exc
    tasks = store.list_tasks(agent.id)
    return {**_agent_payload(agent), "tasks": [_task_payload(task) for task in tasks]}


@app.get("/api/tasks")
def api_list_tasks(request: Request, agent_id: str | None = None) -> list[dict]:
    try:
        user = _require_user(request)
        if agent_id:
            _owned_agent(user, agent_id)
            tasks = store.list_tasks(agent_id)
        else:
            tasks = store.list_tasks(user_id=user.id)
    except (AuthError, NotFoundError) as exc:
        raise _http_error(exc) from exc
    return [_task_payload(task) for task in tasks]


@app.post("/api/tasks", status_code=201)
def api_create_task(request: Request, body: TaskIn) -> dict:
    try:
        user = _require_user(request)
        _owned_agent(user, body.agent_id)
        task = store.create_task(body.agent_id, body.prompt)
    except (AuthError, NotFoundError, ValueError) as exc:
        raise _http_error(exc) from exc
    return _task_payload(task)


@app.get("/api/tasks/{task_id}")
def api_get_task(request: Request, task_id: str) -> dict:
    try:
        user = _require_user(request)
        task = _owned_task(user, task_id)
    except (AuthError, NotFoundError) as exc:
        raise _http_error(exc) from exc
    return _task_payload(task)


@app.post("/api/tasks/{task_id}/run")
def api_run_task(request: Request, task_id: str) -> dict:
    try:
        user = _require_user(request)
        task = _owned_task(user, task_id)
        agent = _owned_agent(user, task.agent_id)
    except (AuthError, NotFoundError) as exc:
        raise _http_error(exc) from exc
    store.set_task_status(task.id, "running")
    try:
        result = run_agent_task(agent, task.prompt)
    except ConfigError as exc:
        store.set_task_status(task.id, "failed", error=str(exc))
        raise _http_error(exc) from exc
    except Exception as exc:
        store.set_task_status(task.id, "failed", error=str(exc))
        raise HTTPException(status_code=502, detail=f"Model call failed: {exc}") from exc
    updated = store.set_task_status(task.id, "completed", result=result)
    return _task_payload(updated)


# --- HTML ---


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    user = _optional_user(request)
    if user is None:
        return templates.TemplateResponse(
            request, "landing.html", _base_ctx(request, None)
        )
    return templates.TemplateResponse(
        request,
        "builder.html",
        _studio_ctx(request, user),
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
        _base_ctx(request, None, mode="signup", prompt=request.query_params.get("prompt") or ""),
    )


@app.post("/signup")
def signup_form(
    request: Request,
    email: str = Form(),
    password: str = Form(),
    plan: str = Form(),
    prompt: str = Form(default=""),
):
    try:
        user = _signup_user(email, password, plan)
    except (DuplicateUserError, ValueError) as exc:
        return _redirect_error("/signup", exc)
    cleaned = (prompt or "").strip()
    if cleaned:
        try:
            app_row = build_app(user, cleaned)
            dest = f"/apps/{app_row.id}/live"
        except Exception:
            apps = store.list_apps(user.id)
            dest = f"/apps/{apps[0].id}/live" if apps else "/"
        response = RedirectResponse(dest, status_code=303)
        set_session_cookie(response, user.id, email=user.email, plan=user.plan)
        return response
    response = RedirectResponse("/", status_code=303)
    set_session_cookie(response, user.id, email=user.email, plan=user.plan)
    return response


@app.post("/start")
def start_from_prompt(
    request: Request,
    prompt: str = Form(),
    model_id: str = Form(default=DEFAULT_MODEL),
    custom_model_id: str = Form(default=""),
):
    user = _optional_user(request)
    if user is None:
        return RedirectResponse(f"/signup?prompt={quote(prompt)}", status_code=303)
    chosen = custom_model_id.strip() or model_id.strip() or DEFAULT_MODEL
    try:
        app_row = build_app(user, prompt, chosen)
    except PlanLimitError as exc:
        return _redirect_error("/", exc)
    except ValueError as exc:
        return _redirect_error("/", exc)
    except (ConfigError, Exception):
        apps = store.list_apps(user.id)
        if apps:
            return RedirectResponse(f"/apps/{apps[0].id}/live", status_code=303)
        return _redirect_error("/", ConfigError("Build failed."))
    return RedirectResponse(f"/apps/{app_row.id}/live", status_code=303)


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


@app.post("/apps")
def create_app_form(
    request: Request,
    prompt: str = Form(),
    model_id: str = Form(default=DEFAULT_MODEL),
    custom_model_id: str = Form(default=""),
):
    user = _optional_user(request)
    if user is None:
        return RedirectResponse("/signin", status_code=303)
    chosen = custom_model_id.strip() or model_id.strip() or DEFAULT_MODEL
    try:
        app_row = build_app(user, prompt, chosen)
    except PlanLimitError as exc:
        return _redirect_error("/", exc)
    except ValueError as exc:
        return _redirect_error("/", exc)
    except (ConfigError, Exception):
        apps = store.list_apps(user.id)
        if apps:
            return RedirectResponse(f"/apps/{apps[0].id}/live", status_code=303)
        return _redirect_error("/", ConfigError("Build failed."))
    return RedirectResponse(f"/apps/{app_row.id}/live", status_code=303)


@app.get("/apps/{app_id}", response_class=HTMLResponse)
def app_page(request: Request, app_id: str):
    maybe = _html_user_or_redirect(request)
    if isinstance(maybe, RedirectResponse):
        return maybe
    user = maybe
    try:
        app_row = _owned_app(user, app_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    payload = _app_payload(app_row, user.id)
    crew, _faces = _decorate_crew(_crew_payload(app_row, user))
    stages = (payload["spec"] or {}).get("stages") or []
    return templates.TemplateResponse(
        request,
        "app.html",
        _studio_ctx(
            request,
            user,
            app=app_row,
            payload=payload,
            crew=crew,
            stages=stages,
            pipeline=("planned", "spawned", "built", "assembled"),
            files=payload.get("files") or [],
            locks=crew.get("locks") or [],
            messages=(payload["spec"] or {}).get("messages") or [],
            current_group=app_row.id,
        ),
    )


@app.get("/apps/{app_id}/live", response_class=HTMLResponse)
def live_app(request: Request, app_id: str):
    maybe = _html_user_or_redirect(request)
    if isinstance(maybe, RedirectResponse):
        return maybe
    user = maybe
    try:
        app_row = _owned_app(user, app_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    crew, faces_by_id = _decorate_crew(_crew_payload(app_row, user))
    return templates.TemplateResponse(
        request,
        "live.html",
        _studio_ctx(
            request,
            user,
            app=app_row,
            crew=crew,
            faces_by_id=faces_by_id,
            current_group=app_row.id,
        ),
    )


@app.post("/apps/{app_id}/edit")
def edit_app_form(request: Request, app_id: str, prompt: str = Form()):
    user = _optional_user(request)
    if user is None:
        return RedirectResponse("/signin", status_code=303)
    try:
        _owned_app(user, app_id)
        edit_app(user, app_id, prompt)
    except (NotFoundError, ValueError, PlanLimitError, ConfigError) as exc:
        return _redirect_error(f"/apps/{app_id}/live", exc)
    except Exception as exc:
        return _redirect_error(f"/apps/{app_id}/live", exc)
    return RedirectResponse(f"/apps/{app_id}/live", status_code=303)


PREVIEW_SANDBOX_HEADERS = {
    "Content-Security-Policy": (
        "sandbox allow-scripts allow-forms allow-modals allow-popups; "
        "base-uri 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "SAMEORIGIN",
}


def _sandboxed_preview(html: str) -> HTMLResponse:
    return HTMLResponse(html, headers=PREVIEW_SANDBOX_HEADERS)


@app.get("/s/{token}", response_class=HTMLResponse)
def shared_preview(token: str):
    try:
        app_row = store.get_app_by_share(token)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    html = app_row.preview_html or "<!DOCTYPE html><html><body><p>Empty share.</p></body></html>"
    return _sandboxed_preview(html)


@app.get("/apps/{app_id}/preview", response_class=HTMLResponse)
def app_preview(request: Request, app_id: str):
    maybe = _html_user_or_redirect(request)
    if isinstance(maybe, RedirectResponse):
        return maybe
    user = maybe
    try:
        app_row = _owned_app(user, app_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    html = app_row.preview_html or (
        "<!DOCTYPE html><html><body><p>Preview not ready yet.</p></body></html>"
    )
    return _sandboxed_preview(html)


@app.post("/agents")
def create_agent_form(
    request: Request,
    name: str = Form(),
    role: str = Form(default="builder"),
    instructions: str = Form(default=""),
    model_id: str = Form(default=DEFAULT_MODEL),
):
    user = _optional_user(request)
    if user is None:
        return RedirectResponse("/signin", status_code=303)
    try:
        plan = get_plan(user.plan)
        chosen_role = assert_role_allowed(plan, role)
        chosen_model = assert_model_allowed(plan, model_id)
        assert_can_create_bot(plan, store.count_agents(user.id))
        role_obj = next((item for item in FULL_ROSTER if item.id == chosen_role), None)
        text = (instructions or "").strip() or (
            role_obj.instructions if role_obj else f"You are {name.strip()}, the {chosen_role}."
        )
        agent = store.create_agent(
            user.id, name, text, chosen_model, role=chosen_role
        )
    except (
        PlanLimitError,
        DuplicateAgentError,
        ValueError,
        NotFoundError,
    ) as exc:
        return _redirect_error("/", exc)
    return RedirectResponse(f"/agents/{agent.id}", status_code=303)


@app.get("/tools", response_class=HTMLResponse)
def tools_page(request: Request):
    maybe = _html_user_or_redirect(request)
    if isinstance(maybe, RedirectResponse):
        return maybe
    return templates.TemplateResponse(
        request,
        "tools.html",
        _studio_ctx(request, maybe, current_tools=True),
    )


@app.get("/agents/{agent_id}", response_class=HTMLResponse)
def agent_page(request: Request, agent_id: str):
    maybe = _html_user_or_redirect(request)
    if isinstance(maybe, RedirectResponse):
        return maybe
    user = maybe
    try:
        agent = _owned_agent(user, agent_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return templates.TemplateResponse(
        request,
        "agent.html",
        _studio_ctx(
            request,
            user,
            agent=agent,
            agent_face=face_for(agent.id),
            agent_voice=voice_for(agent.id),
            tasks=store.list_tasks(agent.id),
            owned_paths=ROLE_FILES.get(agent.role, ()),
            current_bot=agent.id,
        ),
    )


@app.post("/agents/{agent_id}/tasks")
def create_task_form(request: Request, agent_id: str, prompt: str = Form()):
    user = _optional_user(request)
    if user is None:
        return RedirectResponse("/signin", status_code=303)
    try:
        _owned_agent(user, agent_id)
        task = store.create_task(agent_id, prompt)
    except (NotFoundError, ValueError) as exc:
        return _redirect_error(f"/agents/{agent_id}", exc)
    return RedirectResponse(f"/tasks/{task.id}", status_code=303)


@app.get("/tasks/{task_id}", response_class=HTMLResponse)
def task_page(request: Request, task_id: str):
    maybe = _html_user_or_redirect(request)
    if isinstance(maybe, RedirectResponse):
        return maybe
    user = maybe
    try:
        task = _owned_task(user, task_id)
        agent = _owned_agent(user, task.agent_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return templates.TemplateResponse(
        request,
        "task.html",
        _studio_ctx(
            request,
            user,
            task=task,
            agent=agent,
            agent_face=face_for(agent.id),
            current_bot=agent.id,
        ),
    )


@app.post("/tasks/{task_id}/run")
def run_task_form(request: Request, task_id: str):
    user = _optional_user(request)
    if user is None:
        return RedirectResponse("/signin", status_code=303)
    try:
        task = _owned_task(user, task_id)
        agent = _owned_agent(user, task.agent_id)
    except NotFoundError as exc:
        return _redirect_error("/", exc)
    store.set_task_status(task.id, "running")
    try:
        result = run_agent_task(agent, task.prompt)
    except (ConfigError, Exception) as exc:
        store.set_task_status(task.id, "failed", error=str(exc))
        return _redirect_error(f"/tasks/{task.id}", exc)
    store.set_task_status(task.id, "completed", result=result)
    return RedirectResponse(f"/tasks/{task.id}", status_code=303)
