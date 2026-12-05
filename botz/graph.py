"""LangGraph: one-agent tasks and the full-stack multi-agent builder.

Builder: START → plan → spawn → crew → assemble → END

Crew bots collaborate on a thread, stick to their role, and take exclusive
file locks held through the turn so the studio can show who is in a file.
Architect and designer run in parallel after planner; two bots never share
a path. Out-of-role work is reassigned to the owning bot.
Tests inject `invoke_llm` so graphs run without OPENROUTER_API_KEY.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from botz.design import DESIGN_RULES, ui_contract
from botz.domain import Agent, FileWrite, LockBusyError, PlanLimitError, RoleViolationError, User
from botz.engine import agent_for_role, write_file
from botz.locks import DEFAULT_WAIT, claim_path
from botz.plans import assert_can_create_bot, assert_role_allowed, get_plan, roster_for
from botz.preview import compose_preview, extract_html, fallback_app, files_map
from botz.product import derive_product, specialize
from botz.prompts import planner_instructions, turn_instructions, turn_prompt
from botz.roles import (
    ROLE_ORDER,
    ROLE_PRIMARY,
    assert_role_may_write,
    default_file_for,
    path_for_prompt,
    roles_for_edit,
)
from botz import store

# Planner first. Architect + designer may run together (different files).
CREW_STAGES: tuple[tuple[str, ...], ...] = (
    ("planner",),
    ("architect", "designer"),
    ("builder",),
    ("reviewer",),
)

InvokeFn = Callable[[dict[str, Any]], str]


def _minimum_pages(prompt: str = "", title: str = "") -> list[dict]:
    return [dict(page) for page in derive_product(prompt, title)["pages"]]


class TaskState(TypedDict, total=False):
    agent_name: str
    instructions: str
    model_id: str
    task_prompt: str
    result: str


class BuildState(TypedDict, total=False):
    user_id: str
    app_id: str
    prompt: str
    model_id: str
    plan_id: str
    available_roles: list[str]
    title: str
    summary: str
    pages: list[dict]
    entities: list[dict]
    routes: list[dict]
    planned_roles: list[dict]
    agent_ids: list[str]
    contributions: list[dict]
    messages: list[dict]
    writes: list[dict]
    coordination: list[dict]
    edits: list[str]
    preview_html: str
    spec_json: str
    stages: list[str]
    editing: bool


def _default_invoke(state: dict[str, Any]) -> str:
    from botz.llm import complete

    path = str(state.get("path") or "")
    html = path.endswith(".html")
    tokens = 8192 if html else 2048
    timeout = 45.0 if html else 25.0
    return complete(
        instructions=state["instructions"],
        prompt=state["task_prompt"],
        model_id=state["model_id"],
        max_tokens=int(state.get("max_tokens") or tokens),
        timeout=float(state.get("timeout") or timeout),
    )


def _safe_invoke(invoke: InvokeFn, state: dict[str, Any]) -> str:
    try:
        return (invoke(state) or "").strip()
    except Exception:
        return ""


def _seed_file(path: str, product: dict[str, Any], state: BuildState) -> str:
    title = state.get("title") or product.get("title") or "Untitled"
    summary = state.get("summary") or product.get("summary") or ""
    if path.endswith(".sql"):
        return str(product.get("schema") or "")
    if path.endswith("api.json"):
        return json.dumps(product.get("routes") or [], indent=2)
    if path.endswith(".json"):
        return json.dumps(
            {
                "title": title,
                "summary": summary,
                "pages": state.get("pages") or product.get("pages") or [],
                "entities": state.get("entities") or product.get("entities") or [],
                "routes": state.get("routes") or product.get("routes") or [],
            },
            indent=2,
        )
    if path.endswith(".css"):
        paper = product.get("paper") or "#FFF8EE"
        ink = product.get("ink") or "#2A241C"
        accent = product.get("accent") or "#E07A4A"
        muted = product.get("muted") or "#7A7166"
        line = product.get("line") or "#E8DCCB"
        card = product.get("card") or "#FFFCF8"
        display = product.get("display") or "Palatino, Georgia, serif"
        return (
            f":root{{--paper:{paper};--ink:{ink};--accent:{accent};"
            f"--muted:{muted};--line:{line};--card:{card};}}"
            f"html,body{{margin:0;background:var(--paper);color:var(--ink);"
            "font:15px/1.5 ui-rounded,Nunito,ui-sans-serif,system-ui,sans-serif;}}"
            f"h1,h2,h3,.serif{{font-family:{display};font-weight:500;"
            "letter-spacing:-0.03em;}}"
            "button,input,select,textarea{font:inherit;}"
            "button.go,button[type=submit]{background:var(--accent);color:var(--paper);"
            "border:0;padding:10px 16px;cursor:pointer;}"
        )
    if path.endswith(".html"):
        return fallback_app(
            title=str(title),
            summary=str(summary),
            pages=list(state.get("pages") or product.get("pages") or []),
            prompt=state["prompt"],
            schema=str(product.get("schema") or ""),
            routes=list(state.get("routes") or product.get("routes") or []),
        )
    if path.endswith(".md"):
        return str(summary or title)
    return ""


def compile_task_graph(*, invoke_llm: InvokeFn | None = None):
    invoke = invoke_llm or _default_invoke

    def run(state: TaskState) -> dict[str, str]:
        return {"result": invoke(dict(state))}

    builder = StateGraph(TaskState)
    builder.add_node("run", run)
    builder.add_edge(START, "run")
    builder.add_edge("run", END)
    return builder.compile()


def run_agent_task(
    agent: Agent,
    prompt: str,
    *,
    invoke_llm: InvokeFn | None = None,
) -> str:
    graph = compile_task_graph(invoke_llm=invoke_llm)
    output = graph.invoke(
        {
            "agent_name": agent.name,
            "instructions": agent.instructions,
            "model_id": agent.model_id,
            "task_prompt": prompt,
        }
    )
    return output.get("result") or ""


def _extract_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fenced:
        cleaned = fenced.group(1).strip()
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", cleaned)
        if match:
            try:
                data = json.loads(match.group(0))
                if isinstance(data, dict):
                    return data
            except json.JSONDecodeError:
                pass
    return {}


def _lock_rows(app_id: str) -> list[dict[str, str]]:
    return [
        {
            "path": lock.path,
            "holder_id": lock.holder_id,
            "claimed_at": lock.claimed_at,
        }
        for lock in store.list_file_locks(app_id)
    ]


def _flush_crew(
    app_id: str,
    *,
    messages: list[dict],
    writes: list[dict],
    coordination: list[dict],
    title: str | None = None,
) -> None:
    app = store.get_app(app_id)
    spec: dict[str, Any] = {}
    if app.spec:
        try:
            spec = json.loads(app.spec)
        except json.JSONDecodeError:
            spec = {}
    spec["messages"] = messages
    spec["writes"] = writes
    spec["coordination"] = coordination
    spec["locks"] = _lock_rows(app_id)
    store.set_app_status(app_id, "running", spec=json.dumps(spec), title=title)


def _write_record(
    result: FileWrite,
    *,
    from_id: str | None = None,
    from_role: str | None = None,
) -> dict[str, Any]:
    return {
        "path": result.path,
        "status": result.status,
        "writer_id": result.writer_id,
        "owner_role": result.owner_role,
        "reason": result.reason,
        "from_id": from_id,
        "from_role": from_role,
    }


def compile_app_builder_graph(
    *, invoke_llm: InvokeFn | None = None, mode: str = "create"
):
    invoke = invoke_llm or _default_invoke

    def plan(state: BuildState) -> dict[str, Any]:
        roles = state.get("available_roles") or list(ROLE_ORDER)
        raw = _safe_invoke(
            invoke,
            {
                "instructions": planner_instructions(roles),
                "task_prompt": state["prompt"],
                "model_id": state["model_id"],
                "stage": "plan",
                "role": "planner",
                "max_tokens": 2048,
            },
        )
        data = _extract_json(raw)
        allowed = set(roles)
        planned = []
        for item in data.get("roles") or []:
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or "").strip()
            if role not in allowed:
                continue
            planned.append(
                {
                    "role": role,
                    "name": str(item.get("name") or role.title()).strip()[:80],
                    "instructions": str(
                        item.get("instructions") or f"You are the {role}."
                    ).strip(),
                }
            )
        if not planned:
            plan_obj = get_plan(state["plan_id"])
            for role in roster_for(plan_obj):
                planned.append(
                    {
                        "role": role.id,
                        "name": role.label,
                        "instructions": role.instructions,
                    }
                )
        pages = []
        for item in data.get("pages") or []:
            if isinstance(item, dict) and item.get("name"):
                pages.append(
                    {
                        "name": str(item.get("name")),
                        "purpose": str(item.get("purpose") or ""),
                    }
                )
        title = str(data.get("title") or "").strip()
        product = derive_product(state["prompt"], title)
        if not title:
            title = product["title"]
        if len(pages) < 8:
            pages = [dict(page) for page in product["pages"]]
        entities = [item for item in (data.get("entities") or []) if isinstance(item, dict)]
        if len(entities) < 2:
            entities = [dict(item) for item in product["entities"]]
        routes = [item for item in (data.get("routes") or []) if isinstance(item, dict)]
        if len(routes) < 6:
            routes = [dict(item) for item in product["routes"]]
        summary = str(data.get("summary") or state["prompt"]).strip()
        return {
            "title": title,
            "summary": summary,
            "pages": pages,
            "entities": entities,
            "routes": routes,
            "planned_roles": planned,
            "messages": [],
            "stages": ["planned"],
        }

    def spawn(state: BuildState) -> dict[str, Any]:
        user = store.get_user(state["user_id"])
        plan_obj = get_plan(user.plan)
        existing = store.list_agents(user.id)
        by_role: dict[str, Agent] = {}
        for agent in existing:
            by_role.setdefault(agent.role, agent)
        used_names = {agent.name for agent in existing}
        spawned_ids: list[str] = []
        for spec in state.get("planned_roles") or []:
            role = assert_role_allowed(plan_obj, spec["role"])
            reused = by_role.get(role)
            if reused:
                spawned_ids.append(reused.id)
                continue
            assert_can_create_bot(plan_obj, store.count_agents(user.id))
            name = spec["name"]
            if name in used_names:
                name = f"{name} {role}"
            agent = store.create_agent(
                user.id,
                name,
                spec["instructions"],
                state["model_id"],
                role=role,
                app_id=state["app_id"],
            )
            by_role[role] = agent
            used_names.add(agent.name)
            spawned_ids.append(agent.id)
        if not spawned_ids:
            raise PlanLimitError("No agents could be spawned for this plan.")
        stages = list(state.get("stages") or [])
        if "spawned" not in stages:
            stages.append("spawned")
        return {"agent_ids": spawned_ids, "stages": stages}

    def crew(state: BuildState) -> dict[str, Any]:
        agents = [store.get_agent(agent_id) for agent_id in state.get("agent_ids") or []]
        by_role: dict[str, Agent] = {}
        for agent in agents:
            by_role.setdefault(agent.role, agent)
        existing = files_map(store.list_files(state["app_id"]))
        editing = bool(state.get("editing"))
        outline = json.dumps(
            {
                "title": state.get("title"),
                "summary": state.get("summary"),
                "pages": state.get("pages"),
                "entities": state.get("entities"),
                "routes": state.get("routes"),
            },
            indent=2,
        )
        messages: list[dict] = list(state.get("messages") or [])
        contributions: list[dict] = []
        writes: list[dict] = []
        coordination: list[dict] = list(state.get("coordination") or [])
        product = derive_product(state["prompt"], str(state.get("title") or ""))
        bag_lock = threading.Lock()
        wanted = set(roles_for_edit(state["prompt"])) if editing else None

        def run_turn(agent: Agent, *, path: str | None = None, from_agent: Agent | None = None) -> None:
            editing_now = bool(state.get("editing"))
            if path:
                target = path
            elif editing_now:
                target = path_for_prompt(agent.role, state["prompt"])
            else:
                target = ROLE_PRIMARY.get(agent.role) or default_file_for(agent.role)
            try:
                cleaned = assert_role_may_write(agent.role, target)
            except RoleViolationError as exc:
                owner = agent_for_role(exc.owner_role, agents)
                with bag_lock:
                    coordination.append(
                        {
                            "event": "reassigned",
                            "path": exc.path,
                            "from_id": agent.id,
                            "from_role": agent.role,
                            "to_id": owner.id if owner else None,
                            "to_role": exc.owner_role,
                        }
                    )
                    writes.append(
                        {
                            "path": exc.path,
                            "status": "reassigned" if owner else "rejected",
                            "writer_id": owner.id if owner else None,
                            "owner_role": exc.owner_role,
                            "reason": str(exc),
                            "from_id": agent.id,
                            "from_role": agent.role,
                        }
                    )
                    messages.append(
                        {
                            "agent_id": agent.id,
                            "name": agent.name,
                            "role": agent.role,
                            "path": exc.path,
                            "write": "reassigned" if owner else "rejected",
                            "owner_role": exc.owner_role,
                            "writer_id": owner.id if owner else None,
                            "content": "",
                        }
                    )
                    _flush_crew(
                        state["app_id"],
                        messages=messages,
                        writes=writes,
                        coordination=coordination,
                        title=state.get("title"),
                    )
                if owner is not None and owner.id != agent.id:
                    run_turn(owner, path=exc.path, from_agent=agent)
                return

            task = store.create_task(
                agent.id, f"Crew turn on {cleaned} for {state.get('title')}"
            )
            store.set_task_status(task.id, "running")
            try:
                claim_path(
                    state["app_id"], cleaned, agent.id, wait_seconds=DEFAULT_WAIT
                )
            except LockBusyError as exc:
                result = FileWrite(
                    path=cleaned,
                    status="reassigned",
                    writer_id=exc.holder_id,
                    owner_role=agent.role,
                    reason=str(exc),
                )
                with bag_lock:
                    writes.append(
                        _write_record(
                            result, from_id=agent.id, from_role=agent.role
                        )
                    )
                    messages.append(
                        {
                            "agent_id": agent.id,
                            "name": agent.name,
                            "role": agent.role,
                            "path": cleaned,
                            "write": "reassigned",
                            "owner_role": agent.role,
                            "writer_id": exc.holder_id,
                            "content": "",
                        }
                    )
                    coordination.append(
                        {
                            "event": "busy",
                            "path": cleaned,
                            "from_id": agent.id,
                            "holder_id": exc.holder_id,
                        }
                    )
                    _flush_crew(
                        state["app_id"],
                        messages=messages,
                        writes=writes,
                        coordination=coordination,
                        title=state.get("title"),
                    )
                store.set_task_status(task.id, "failed", error=str(exc))
                return

            with bag_lock:
                coordination.append(
                    {
                        "event": "claimed",
                        "path": cleaned,
                        "holder_id": agent.id,
                        "name": agent.name,
                        "role": agent.role,
                    }
                )
                _flush_crew(
                    state["app_id"],
                    messages=messages,
                    writes=writes,
                    coordination=coordination,
                    title=state.get("title"),
                )

            seeded = _seed_file(cleaned, product, state)
            needs_model = agent.role in {"builder", "designer"} or editing_now
            content = ""
            if needs_model:
                snapshot_messages: list[dict]
                snapshot_files: dict[str, str]
                with bag_lock:
                    snapshot_messages = list(messages)
                    snapshot_files = dict(existing)
                content = _safe_invoke(
                    invoke,
                    {
                        "instructions": turn_instructions(
                            agent.role, agent.name, agent.instructions
                        ),
                        "task_prompt": turn_prompt(
                            user_prompt=state["prompt"],
                            role=agent.role,
                            messages=snapshot_messages,
                            outline=outline,
                            existing_files=snapshot_files,
                            editing=editing_now,
                            path=cleaned,
                            product=product,
                        ),
                        "model_id": state["model_id"],
                        "stage": "contribute",
                        "role": agent.role,
                        "agent_name": agent.name,
                        "path": cleaned,
                    },
                )
            if cleaned.endswith(".html"):
                content = extract_html(content) or content
            if not content:
                content = seeded
            result = write_file(
                state["app_id"],
                agent,
                cleaned,
                content,
                hold=True,
                already_locked=True,
                agents=agents,
            )
            status = "reassigned" if from_agent and result.status == "wrote" else result.status
            with bag_lock:
                if result.status == "wrote":
                    existing[cleaned] = content
                writes.append(
                    _write_record(
                        FileWrite(
                            path=result.path,
                            status=status,
                            writer_id=result.writer_id,
                            owner_role=result.owner_role,
                            reason=result.reason,
                        ),
                        from_id=from_agent.id if from_agent else None,
                        from_role=from_agent.role if from_agent else None,
                    )
                )
                contributions.append(
                    {
                        "agent_id": agent.id,
                        "name": agent.name,
                        "role": agent.role,
                        "content": content,
                        "path": cleaned,
                        "write": status,
                    }
                )
                messages.append(
                    {
                        "agent_id": agent.id,
                        "name": agent.name,
                        "role": agent.role,
                        "path": cleaned,
                        "write": status,
                        "owner_role": result.owner_role,
                        "writer_id": result.writer_id,
                        "from_role": from_agent.role if from_agent else None,
                        "content": "",
                    }
                )
                _flush_crew(
                    state["app_id"],
                    messages=messages,
                    writes=writes,
                    coordination=coordination,
                    title=state.get("title"),
                )
            done = "completed" if result.status == "wrote" else "failed"
            store.set_task_status(task.id, done, result=content)

        def run_stage(batch: list[Agent]) -> None:
            if not batch:
                return
            if len(batch) == 1:
                run_turn(batch[0])
                return
            with ThreadPoolExecutor(max_workers=len(batch)) as pool:
                futs = [pool.submit(run_turn, agent) for agent in batch]
                for fut in futs:
                    fut.result()

        for stage in CREW_STAGES:
            batch = [by_role[role] for role in stage if role in by_role]
            if wanted is not None:
                batch = [agent for agent in batch if agent.role in wanted]
            run_stage(batch)
            existing.update(files_map(store.list_files(state["app_id"])))

        stages = list(state.get("stages") or [])
        if "built" not in stages:
            stages.append("built")
        return {
            "contributions": contributions,
            "messages": messages,
            "writes": writes,
            "coordination": coordination,
            "stages": stages,
        }

    def assemble(state: BuildState) -> dict[str, Any]:
        title = state.get("title") or "Untitled app"
        summary = state.get("summary") or ""
        files = files_map(store.list_files(state["app_id"]))
        edits = [str(item).strip() for item in (state.get("edits") or []) if str(item).strip()]
        if state.get("editing") and state.get("prompt"):
            edits.append(str(state["prompt"]).strip())
        pages, entities, routes, product = specialize(
            prompt=state["prompt"],
            title=title,
            pages=state.get("pages") or [],
            entities=state.get("entities") or [],
            routes=state.get("routes") or [],
        )
        html = compose_preview(
            title=title,
            summary=summary,
            pages=pages,
            prompt=state["prompt"],
            contributions=state.get("contributions") or [],
            files=files,
            routes=routes,
            edits=edits,
        )
        spec = {
            "title": title,
            "summary": summary,
            "pages": pages,
            "entities": entities,
            "routes": routes,
            "product": {
                "id": "derived",
                "digest": product.get("digest"),
                "noun": product.get("noun"),
                "plural": product.get("plural"),
                "layout": product.get("layout"),
                "accent": product.get("accent"),
            },
            "roles": state.get("planned_roles") or [],
            "agent_ids": state.get("agent_ids") or [],
            "messages": state.get("messages") or [],
            "writes": state.get("writes") or [],
            "coordination": state.get("coordination") or [],
            "locks": _lock_rows(state["app_id"]),
            "edits": edits,
            "files": list(files),
            "ui_rules": list(DESIGN_RULES),
            "ui_contract": ui_contract(),
            "stages": list(state.get("stages") or []) + ["assembled"],
        }
        return {
            "preview_html": html,
            "spec_json": json.dumps(spec, indent=2),
            "stages": spec["stages"],
        }

    builder = StateGraph(BuildState)
    builder.add_node("plan", plan)
    builder.add_node("spawn", spawn)
    builder.add_node("crew", crew)
    builder.add_node("assemble", assemble)
    if mode == "edit":
        builder.add_edge(START, "crew")
    else:
        builder.add_edge(START, "plan")
        builder.add_edge("plan", "spawn")
        builder.add_edge("spawn", "crew")
    builder.add_edge("crew", "assemble")
    builder.add_edge("assemble", END)
    return builder.compile()


def run_app_builder(
    user: User,
    app_id: str,
    prompt: str,
    model_id: str,
    *,
    invoke_llm: InvokeFn | None = None,
) -> BuildState:
    plan_obj = get_plan(user.plan)
    graph = compile_app_builder_graph(invoke_llm=invoke_llm)
    output = graph.invoke(
        {
            "user_id": user.id,
            "app_id": app_id,
            "prompt": prompt,
            "model_id": model_id,
            "plan_id": plan_obj.id,
            "available_roles": [role.id for role in roster_for(plan_obj)],
        }
    )
    return output


def run_app_edit(
    user: User,
    app_id: str,
    prompt: str,
    *,
    invoke_llm: InvokeFn | None = None,
) -> BuildState:
    app = store.get_app(app_id)
    spec: dict[str, Any] = {}
    if app.spec:
        try:
            spec = json.loads(app.spec)
        except json.JSONDecodeError:
            spec = {}
    agent_ids = spec.get("agent_ids") or [
        agent.id for agent in store.list_agents(user.id, app.id)
    ]
    if not agent_ids:
        agent_ids = [agent.id for agent in store.list_agents(user.id)]
    graph = compile_app_builder_graph(invoke_llm=invoke_llm, mode="edit")
    return graph.invoke(
        {
            "user_id": user.id,
            "app_id": app.id,
            "prompt": prompt,
            "model_id": app.model_id,
            "plan_id": user.plan,
            "title": app.title or spec.get("title") or "Untitled app",
            "summary": spec.get("summary") or app.prompt,
            "pages": spec.get("pages") or _minimum_pages(app.prompt, app.title or ""),
            "entities": spec.get("entities") or [],
            "routes": spec.get("routes") or [],
            "planned_roles": spec.get("roles") or [],
            "agent_ids": agent_ids,
            "messages": spec.get("messages") or [],
            "edits": spec.get("edits") or [],
            "editing": True,
            "stages": spec.get("stages") or ["planned", "spawned"],
        }
    )
