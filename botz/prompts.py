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
        "Invent a unique product from the user's prompt. Never reuse a habit, studio, "
        "or inventory kit. At least 8 named pages, at least 2 entities, list/detail/"
        "create flows, people, activity, reports, and settings — not a stub. "
        "Page names and entities must come from the prompt's words. "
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
        "Stay in role. If asked to do another role's job, refuse and say REASSIGN. "
        "All model calls are via OpenRouter. Invent this app from the prompt; "
        "never paste a canned kit.\n\n"
        f"{extra}\n"
        "Bind this: Generated UIs must not look generic or AI-made. "
        "Light, warm, airy, friendly — never dark-brooding."
    )


def identity_block(product: dict[str, Any] | None) -> str:
    if not product:
        return ""
    people = ", ".join(
        str(item.get("name") or "") for item in (product.get("people") or [])[:4]
    )
    records = ", ".join(
        str(item.get("title") or "") for item in (product.get("records") or [])[:4]
    )
    return (
        "Product identity (invent from this, never a kit):\n"
        f"title: {product.get('title')}\n"
        f"layout: {product.get('layout')}\n"
        f"noun/plural: {product.get('noun')}/{product.get('plural')}\n"
        f"people: {people}\n"
        f"records: {records}\n"
        f"paper/ink/accent: {product.get('paper')} {product.get('ink')} {product.get('accent')}\n"
        f"statuses: {', '.join(product.get('statuses') or [])}\n"
    )


def turn_prompt(
    *,
    user_prompt: str,
    role: str,
    messages: list[dict[str, Any]],
    outline: str,
    existing_files: dict[str, str] | None = None,
    editing: bool = False,
    path: str | None = None,
    product: dict[str, Any] | None = None,
) -> str:
    target = path or default_file_for(role)
    files_txt = ""
    if existing_files:
        parts = []
        for file_path, body in existing_files.items():
            parts.append(f"--- {file_path} ---\n{body[:1200]}")
        files_txt = "Existing workspace:\n" + "\n\n".join(parts)
    edit_line = (
        "IN-PLACE EDIT of a live full-stack app. Keep all pages and features; "
        "apply the user's change. The user is already inside the app.\n"
        if editing
        else (
            "Build a complete unique product on the first pass. Many pages, real "
            "features, copy taken from the user's words. Never a kit.\n"
        )
    )
    layout = (product or {}).get("layout") or "rail"
    builder_line = (
        (
            "RAW HTML ONLY. Complete document starting with <!DOCTYPE html>. "
            "No markdown fences. Multi-page working app (hash routes) unique to THIS prompt. "
            "At least eight screens named from the identity. Working forms, localStorage, "
            f"search. Match layout '{layout}' (rail, top, split, stack, or board). "
            "Home must match that layout: rail uses stats+cards, top a featured lead, "
            "split a list beside people, stack a long column, board a status kanban. "
            "List, people, and reports follow it too: board kanban, top/stack rows, "
            "split paired columns, rail a table. "
            "Warm paper, serif display. This is a product, not a demo: no App/API/Data "
            "tabs, no 'Live workspace' eyebrow, no kit chrome. Never Ada Morse, never Morning "
            "pottery, never Inter/Roboto, never a habit/studio/inventory kit."
        )
        if role == "builder" and target.endswith(".html")
        else ""
    )
    designer_line = (
        "Write a complete CSS file: warm paper background, serif display, one accent, "
        "airy spacing, no Inter/Roboto, no dark charcoal theme."
        if role == "designer" and target.endswith(".css")
        else ""
    )
    return (
        f"{edit_line}User request:\n{user_prompt}\n\n"
        f"{identity_block(product)}"
        f"Outline:\n{outline}\n\n"
        f"{files_txt}\n\n"
        f"Produce {target} only. {builder_line} {designer_line}"
    )


def design_rules_block() -> str:
    return "\n".join(DESIGN_RULES)
