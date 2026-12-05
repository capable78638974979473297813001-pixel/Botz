"""Graph prompts. UI skill and role contracts are bound here, not in the README."""

from __future__ import annotations

from typing import Any

from botz.design import DESIGN_RULES, ui_contract
from botz.preview import thread_to_text
from botz.roles import ROLE_FILES, default_file_for, role_contract

PLANNER_JSON_KEYS = (
    "title, summary, entities (array of {name, fields}), "
    "pages (array of {name, purpose}), routes (array of {method, path, purpose}), "
    "roles (array of {role, name, instructions})"
)


def planner_instructions(available_roles: list[str]) -> str:
    return (
        "You are the Botz planner for a FULL-STACK app (backend + frontend + data). "
        "The first prompt must produce a real product: at least 8 named pages, "
        "at least 2 entities, list/detail/create flows, people, activity, reports, "
        "and settings — not a 5-page stub or a landing page. "
        "Return JSON only. Keys: "
        f"{PLANNER_JSON_KEYS}. "
        f"Use only these roles: {', '.join(available_roles)}. "
        "One bot per role. Do not emit HTML or CSS.\n\n"
        f"{ui_contract()}\n\n"
        f"{role_contract('planner')}"
    )


def turn_instructions(role: str, name: str, base: str) -> str:
    target = default_file_for(role)
    allowed = ", ".join(ROLE_FILES[role])
    extra = ui_contract() if role in {"designer", "builder", "planner"} else ""
    return (
        f"{base} You are {name}, role {role}. "
        f"{role_contract(role)} "
        f"Write the contents of {target} (allowed: {allowed}). "
        "Stay in role. If asked to do another role's job, refuse and say REASSIGN.\n\n"
        f"{extra}\n"
        "Bind this: Generated UIs must not look generic or AI-made."
    )


def turn_prompt(
    *,
    user_prompt: str,
    role: str,
    messages: list[dict[str, Any]],
    outline: str,
    existing_files: dict[str, str] | None = None,
    editing: bool = False,
) -> str:
    target = default_file_for(role)
    files_txt = ""
    if existing_files:
        parts = []
        for path, body in existing_files.items():
            parts.append(f"--- {path} ---\n{body[:4000]}")
        files_txt = "Existing workspace:\n" + "\n\n".join(parts)
    edit_line = (
        "IN-PLACE EDIT of a live full-stack app. Keep all pages and features; "
        "apply the user's change. The user is already inside the app.\n"
        if editing
        else "Build a complete product on the first pass. Many pages, real features.\n"
    )
    builder_line = (
        "HTML is a multi-page working app (hash routes): Home, Records, Detail, New, "
        "People, Activity, Reports, Settings. Include seed records, search, App/API/Data "
        "layers. Serif display, paper/ink, rail + workspace, working forms. "
        "Generated UIs must not look generic or AI-made."
        if role == "builder"
        else ""
    )
    return (
        f"{edit_line}User request:\n{user_prompt}\n\n"
        f"Outline:\n{outline}\n\n"
        f"{files_txt}\n\n"
        f"Crew thread:\n{thread_to_text(messages)}\n\n"
        f"Produce {target} only. {builder_line}"
    )


def design_rules_block() -> str:
    return "\n".join(DESIGN_RULES)
