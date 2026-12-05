"""Thin web UI and JSON API for agents, tasks, and one graph run."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from botz.config import DEFAULT_MODEL, MODEL_CATALOG, ConfigError
from botz.domain import DuplicateAgentError, NotFoundError
from botz.graph import run_agent_task
from botz import store

ROOT = Path(__file__).parent
templates = Jinja2Templates(directory=str(ROOT / "templates"))

app = FastAPI(title="Botz", version="0.1.0")
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")


class AgentIn(BaseModel):
    name: str = Field(min_length=1)
    instructions: str = Field(min_length=1)
    model_id: str = Field(default=DEFAULT_MODEL, min_length=1)


class TaskIn(BaseModel):
    agent_id: str = Field(min_length=1)
    prompt: str = Field(min_length=1)


def _http_store_error(exc: Exception) -> HTTPException:
    if isinstance(exc, DuplicateAgentError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, NotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    raise exc


def _agent_payload(agent) -> dict:
    return {
        "id": agent.id,
        "name": agent.name,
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


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/favicon.ico")
def favicon() -> Response:
    return Response(status_code=204)


@app.get("/api/models")
def api_models() -> dict:
    return {
        "default": DEFAULT_MODEL,
        "models": [
            {
                "id": model.id,
                "label": model.label,
                "cost": model.cost,
                "notes": model.notes,
            }
            for model in MODEL_CATALOG
        ],
        "note": (
            "Any OpenRouter model id works. Stronger models such as Fable 5.2, "
            "Claude Opus, and o1 cost more than the default (openai/gpt-4o-mini)."
        ),
    }


@app.get("/api/agents")
def api_list_agents() -> list[dict]:
    return [_agent_payload(agent) for agent in store.list_agents()]


@app.post("/api/agents", status_code=201)
def api_create_agent(body: AgentIn) -> dict:
    try:
        agent = store.create_agent(body.name, body.instructions, body.model_id)
    except (DuplicateAgentError, ValueError) as exc:
        raise _http_store_error(exc) from exc
    return _agent_payload(agent)


@app.get("/api/agents/{agent_id}")
def api_get_agent(agent_id: str) -> dict:
    try:
        agent = store.get_agent(agent_id)
    except NotFoundError as exc:
        raise _http_store_error(exc) from exc
    tasks = store.list_tasks(agent.id)
    return {**_agent_payload(agent), "tasks": [_task_payload(task) for task in tasks]}


@app.get("/api/tasks")
def api_list_tasks(agent_id: str | None = None) -> list[dict]:
    return [_task_payload(task) for task in store.list_tasks(agent_id)]


@app.post("/api/tasks", status_code=201)
def api_create_task(body: TaskIn) -> dict:
    try:
        task = store.create_task(body.agent_id, body.prompt)
    except (NotFoundError, ValueError) as exc:
        raise _http_store_error(exc) from exc
    return _task_payload(task)


@app.get("/api/tasks/{task_id}")
def api_get_task(task_id: str) -> dict:
    try:
        task = store.get_task(task_id)
    except NotFoundError as exc:
        raise _http_store_error(exc) from exc
    return _task_payload(task)


@app.post("/api/tasks/{task_id}/run")
def api_run_task(task_id: str) -> dict:
    try:
        task = store.get_task(task_id)
        agent = store.get_agent(task.agent_id)
    except NotFoundError as exc:
        raise _http_store_error(exc) from exc
    store.set_task_status(task.id, "running")
    try:
        result = run_agent_task(agent, task.prompt)
    except ConfigError as exc:
        store.set_task_status(task.id, "failed", error=str(exc))
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        store.set_task_status(task.id, "failed", error=str(exc))
        raise HTTPException(status_code=502, detail=f"Model call failed: {exc}") from exc
    updated = store.set_task_status(task.id, "completed", result=result)
    return _task_payload(updated)


@app.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "home.html",
        {
            "agents": store.list_agents(),
            "models": MODEL_CATALOG,
            "default_model": DEFAULT_MODEL,
            "error": request.query_params.get("error"),
        },
    )


@app.post("/agents")
def create_agent_form(
    name: str = Form(),
    instructions: str = Form(),
    model_id: str = Form(default=DEFAULT_MODEL),
    custom_model_id: str = Form(default=""),
) -> RedirectResponse:
    chosen = custom_model_id.strip() or model_id.strip() or DEFAULT_MODEL
    try:
        agent = store.create_agent(name, instructions, chosen)
    except (DuplicateAgentError, ValueError) as exc:
        return RedirectResponse(f"/?error={exc}", status_code=303)
    return RedirectResponse(f"/agents/{agent.id}", status_code=303)


@app.get("/agents/{agent_id}", response_class=HTMLResponse)
def agent_page(request: Request, agent_id: str) -> HTMLResponse:
    try:
        agent = store.get_agent(agent_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return templates.TemplateResponse(
        request,
        "agent.html",
        {
            "agent": agent,
            "tasks": store.list_tasks(agent.id),
            "error": request.query_params.get("error"),
        },
    )


@app.post("/agents/{agent_id}/tasks")
def create_task_form(agent_id: str, prompt: str = Form()) -> RedirectResponse:
    try:
        task = store.create_task(agent_id, prompt)
    except (NotFoundError, ValueError) as exc:
        return RedirectResponse(f"/agents/{agent_id}?error={exc}", status_code=303)
    return RedirectResponse(f"/tasks/{task.id}", status_code=303)


@app.get("/tasks/{task_id}", response_class=HTMLResponse)
def task_page(request: Request, task_id: str) -> HTMLResponse:
    try:
        task = store.get_task(task_id)
        agent = store.get_agent(task.agent_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return templates.TemplateResponse(
        request,
        "task.html",
        {
            "task": task,
            "agent": agent,
            "error": request.query_params.get("error"),
        },
    )


@app.post("/tasks/{task_id}/run")
def run_task_form(task_id: str) -> RedirectResponse:
    try:
        task = store.get_task(task_id)
        agent = store.get_agent(task.agent_id)
    except NotFoundError as exc:
        return RedirectResponse(f"/?error={exc}", status_code=303)
    store.set_task_status(task.id, "running")
    try:
        result = run_agent_task(agent, task.prompt)
    except (ConfigError, Exception) as exc:
        store.set_task_status(task.id, "failed", error=str(exc))
        return RedirectResponse(f"/tasks/{task.id}?error={exc}", status_code=303)
    store.set_task_status(task.id, "completed", result=result)
    return RedirectResponse(f"/tasks/{task.id}", status_code=303)
