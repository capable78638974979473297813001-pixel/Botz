"""Group voice: the user talks, and every bot on the app replies in one turn.

This is a roundtable, not a 1:1 handoff. Each bot hears the user's spoken
line and the rest of the crew, stays in role, and answers out loud.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from botz.chrome import voice_for
from botz.design import ui_contract
from botz.domain import Agent, App, User
from botz.preview import apply_in_place_change, edit_visible, thread_to_text
from botz.product import looks_like_spoken_edit
from botz.roles import ROLE_ORDER, role_contract
from botz import store

GROUP_VOICE_RULE = (
    "GROUP VOICE CONVERSATION: the user is speaking to the whole crew at once. "
    "You are not in a private 1:1. Hear the user and the other bots. "
    "Reply in 1-3 spoken sentences, in character, in your role only. "
    "Do not impersonate another role. Do not stay silent so others can go first — "
    "everyone answers this turn."
)


def _agents_for_app(user: User, app: App) -> list[Agent]:
    spec: dict = {}
    if app.spec:
        try:
            spec = json.loads(app.spec)
        except json.JSONDecodeError:
            spec = {}
    ids = spec.get("agent_ids") or []
    agents: list[Agent] = []
    seen: set[str] = set()
    for agent_id in ids:
        try:
            agent = store.get_agent(agent_id)
        except Exception:
            continue
        if agent.user_id != user.id or agent.id in seen:
            continue
        agents.append(agent)
        seen.add(agent.id)
    if len(agents) < 2:
        for agent in store.list_agents(user.id):
            if agent.id not in seen:
                agents.append(agent)
                seen.add(agent.id)
    rank = {role: index for index, role in enumerate(ROLE_ORDER)}
    agents.sort(key=lambda item: rank.get(item.role, 99))
    return agents


def _invoke(invoke_llm, agent: Agent, transcript: str, thread: list[dict]) -> str:
    import botz.graph as graph_mod

    invoke = invoke_llm or graph_mod._default_invoke
    return invoke(
        {
            "instructions": (
                f"{agent.instructions} You are {agent.name}, role {agent.role}. "
                f"{role_contract(agent.role)} {GROUP_VOICE_RULE} "
                "Generated UIs must not look generic or AI-made. "
                f"{ui_contract() if agent.role in {'designer', 'builder', 'planner'} else ''}"
            ),
            "task_prompt": (
                f"User said (spoken to the whole crew):\n{transcript}\n\n"
                f"Group thread:\n{thread_to_text(thread)}"
            ),
            "model_id": agent.model_id,
            "stage": "voice",
            "role": agent.role,
            "agent_name": agent.name,
            "group": True,
        }
    ).strip()


def run_group_talk(
    user: User,
    app_id: str,
    transcript: str,
    *,
    invoke_llm=None,
) -> dict:
    """One spoken user turn → every crew bot replies. Parallel, then persist."""
    cleaned = transcript.strip()
    if not cleaned:
        raise ValueError("Say something to the crew.")
    app = store.get_app(app_id)
    if app.user_id != user.id:
        raise ValueError("That app is not on this account.")
    agents = _agents_for_app(user, app)
    if len(agents) < 2:
        raise ValueError("Group voice needs at least two bots on this app.")
    spec: dict = {}
    if app.spec:
        try:
            spec = json.loads(app.spec)
        except json.JSONDecodeError:
            spec = {}
    thread = list(spec.get("messages") or [])
    user_turn = {
        "agent_id": None,
        "name": "You",
        "role": "user",
        "content": cleaned,
        "voice": True,
        "group": True,
    }
    thread.append(user_turn)

    def reply(agent: Agent) -> tuple[Agent, str]:
        return agent, _invoke(invoke_llm, agent, cleaned, thread)

    with ThreadPoolExecutor(max_workers=max(2, len(agents))) as pool:
        pairs = list(pool.map(reply, agents))

    spoken = []
    for agent, content in pairs:
        note = {
            "agent_id": agent.id,
            "name": agent.name,
            "role": agent.role,
            "content": content,
            "voice": True,
            "group": True,
        }
        thread.append(note)
        spoken.append(
            {
                "agent_id": agent.id,
                "name": agent.name,
                "role": agent.role,
                "spoken": content,
                "voice": voice_for(agent.id),
            }
        )
        task = store.create_task(agent.id, f"Group voice: {cleaned[:80]}")
        store.set_task_status(task.id, "completed", result=content)

    html = app.preview_html
    applied_edit = False
    if looks_like_spoken_edit(cleaned):
        applied_edit = True
        try:
            from botz.graph import run_app_edit

            result = run_app_edit(user, app.id, cleaned, invoke_llm=invoke_llm)
            html = result.get("preview_html") or html
            raw = result.get("spec_json")
            if raw:
                try:
                    edited = json.loads(raw)
                    edits = list(edited.get("edits") or spec.get("edits") or [])
                    spec.update(edited)
                    spec["edits"] = edits
                except json.JSONDecodeError:
                    pass
            spec.setdefault("edits", [])
            if cleaned not in spec["edits"]:
                spec["edits"].append(cleaned)
        except Exception:
            if html and not edit_visible(html, cleaned):
                html = apply_in_place_change(html, cleaned)
            spec.setdefault("edits", []).append(cleaned)
    spec["messages"] = thread
    spec["voice"] = {
        "mode": "group",
        "last_transcript": cleaned,
        "last_speakers": [item["role"] for item in spoken],
    }
    store.set_app_status(
        app.id,
        app.status if app.status == "completed" else "completed",
        title=app.title,
        spec=json.dumps(spec, indent=2),
        preview_html=html,
    )
    return {
        "mode": "group",
        "transcript": cleaned,
        "replies": spoken,
        "messages": thread,
        "applied_edit": applied_edit,
        "spoken_playlist": [
            f"{item['name']} ({item['role']}): {item['spoken']}" for item in spoken
        ],
    }
