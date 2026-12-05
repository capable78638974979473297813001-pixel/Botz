"""Compose a full-stack preview (App + API + Data) with a human UI."""

from __future__ import annotations

import json
import re
from html import escape
from pathlib import Path
from typing import Any

from botz.design import TOKENS

SHELL_PATH = Path(__file__).parent / "shells" / "fullstack.html"

GENERIC_MARKERS = (
    "welcome to your app",
    "get started in seconds",
    "lorem ipsum",
    "emoji feature",
)

DEFAULT_PAGES: list[dict[str, str]] = [
    {"name": "Home", "purpose": "Dashboard with counts and recent activity."},
    {"name": "Records", "purpose": "Searchable list of primary records."},
    {"name": "Record", "purpose": "Detail and edit a single record."},
    {"name": "New", "purpose": "Create a record."},
    {"name": "People", "purpose": "Members and roles."},
    {"name": "Activity", "purpose": "Audit trail of changes."},
    {"name": "Reports", "purpose": "Summaries over the data layer."},
    {"name": "Settings", "purpose": "Workspace name, appearance, danger zone."},
]

DEFAULT_ENTITIES: list[dict[str, Any]] = [
    {"name": "Record", "fields": ["title", "status", "owner", "notes"]},
    {"name": "Person", "fields": ["name", "role", "email"]},
]

DEFAULT_ROUTES: list[dict[str, str]] = [
    {"method": "GET", "path": "/api/records", "purpose": "List records"},
    {"method": "POST", "path": "/api/records", "purpose": "Create a record"},
    {"method": "GET", "path": "/api/records/:id", "purpose": "Fetch one record"},
    {"method": "PATCH", "path": "/api/records/:id", "purpose": "Update a record"},
    {"method": "DELETE", "path": "/api/records/:id", "purpose": "Remove a record"},
    {"method": "GET", "path": "/api/people", "purpose": "List people"},
    {"method": "GET", "path": "/api/activity", "purpose": "Audit trail"},
    {"method": "GET", "path": "/api/reports", "purpose": "Aggregates"},
]

DEFAULT_SCHEMA = """CREATE TABLE records (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  status TEXT NOT NULL,
  owner TEXT,
  notes TEXT
);
CREATE TABLE people (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  role TEXT,
  email TEXT
);
CREATE TABLE activity (
  id TEXT PRIMARY KEY,
  at TEXT,
  text TEXT
);"""


def extract_html(text: str) -> str:
    cleaned = (text or "").strip()
    fenced = re.search(r"```(?:html)?\s*([\s\S]*?)```", cleaned)
    if fenced:
        cleaned = fenced.group(1).strip()
    return cleaned


def extract_body(html: str) -> str:
    match = re.search(r"<body[^>]*>([\s\S]*)</body>", html, re.I)
    if match:
        return match.group(1).strip()
    return html


def looks_generic(html: str) -> bool:
    lower = (html or "").lower()
    if any(marker in lower for marker in GENERIC_MARKERS):
        return True
    if re.search(r"font-family[^;}{]*\binter\b", lower):
        return True
    if re.search(r"font-family[^;}{]*\broboto\b", lower):
        return True
    return False


def looks_like_app(html: str) -> bool:
    if not html:
        return False
    lower = html.lower()
    if "<html" not in lower and "<body" not in lower:
        return False
    if "<pre>" in lower and "<button" not in lower and "<input" not in lower:
        return False
    return any(
        token in lower
        for token in ("<button", "<input", "<textarea", "<select", "localstorage")
    )


def is_deep_app(html: str, pages: list[dict] | None = None) -> bool:
    if not looks_like_app(html) or looks_generic(html):
        return False
    lower = html.lower()
    names = [str(item.get("name") or "").lower() for item in (pages or []) if item.get("name")]
    hits = sum(1 for name in names if name and name in lower)
    if hits >= 6:
        return True
    if "location.hash" in html or "hashchange" in lower:
        return True
    if html.count("data-page") >= 6:
        return True
    return False


def last_builder_html(contributions: list[dict]) -> str:
    html = ""
    for item in contributions:
        if str(item.get("role") or "") != "builder":
            continue
        html = extract_html(str(item.get("content") or ""))
    return html


def files_map(files: list[Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in files:
        path = getattr(item, "path", None) or (item.get("path") if isinstance(item, dict) else None)
        content = getattr(item, "content", None) or (
            item.get("content") if isinstance(item, dict) else None
        )
        if path and content is not None:
            out[str(path)] = str(content)
    return out


def _pages(pages: list[dict] | None) -> list[dict[str, str]]:
    cleaned = []
    for item in pages or []:
        if isinstance(item, dict) and item.get("name"):
            cleaned.append(
                {
                    "name": str(item.get("name")),
                    "purpose": str(item.get("purpose") or ""),
                }
            )
    if len(cleaned) < 8:
        return [dict(page) for page in DEFAULT_PAGES]
    return cleaned


def _schema_text(raw: str) -> str:
    text = (raw or "").strip()
    if "create table" in text.lower():
        return text
    return DEFAULT_SCHEMA


def _routes(api: str, routes: list[dict] | None) -> list[dict[str, str]]:
    if routes:
        out = []
        for item in routes:
            if isinstance(item, dict) and (item.get("path") or item.get("method")):
                out.append(
                    {
                        "method": str(item.get("method") or "GET"),
                        "path": str(item.get("path") or ""),
                        "purpose": str(item.get("purpose") or ""),
                    }
                )
        if out:
            return out
    if api:
        try:
            parsed = json.loads(api)
            if isinstance(parsed, list):
                return _routes("", parsed)
        except json.JSONDecodeError:
            return [{"method": "GET", "path": "/api/records", "purpose": api[:180]}]
    return [dict(item) for item in DEFAULT_ROUTES]


def _seed_records(title: str, prompt: str) -> list[dict[str, str]]:
    hint = (prompt or title or "workspace").strip()[:72]
    stems = (
        ("Morning stretch", "on-track", "Ada"),
        ("No screens after nine", "at-risk", "Bo"),
        ("Walk the block", "on-track", "Ada"),
        ("Write one paragraph", "paused", "Bo"),
        ("Water first", "on-track", "Ada"),
        ("Inbox to zero Friday", "at-risk", "Bo"),
        ("Weekly recap", "on-track", "Nia"),
        ("Shared check-in", "on-track", "Ada"),
    )
    records = []
    for index, (name, status, owner) in enumerate(stems, start=1):
        records.append(
            {
                "id": f"r{index}",
                "title": name,
                "status": status,
                "owner": owner,
                "notes": f"{hint} — {name.lower()}.",
            }
        )
    return records


def _seed_people() -> list[dict[str, str]]:
    return [
        {"id": "p1", "name": "Ada Morse", "role": "Owner", "email": "ada@studio"},
        {"id": "p2", "name": "Bo Ellison", "role": "Editor", "email": "bo@studio"},
        {"id": "p3", "name": "Nia Park", "role": "Reviewer", "email": "nia@studio"},
    ]


def _seed_activity(title: str, edits: list[str]) -> list[dict[str, str]]:
    items = [
        {"at": "today", "text": f"{title} workspace opened with seed records."},
        {"at": "today", "text": "Ada logged a morning stretch."},
        {"at": "yesterday", "text": "Bo marked screens-after-nine as at-risk."},
        {"at": "yesterday", "text": "Schema and API routes published."},
    ]
    for edit in edits:
        items.insert(0, {"at": "just now", "text": f"In-place edit: {edit.strip()[:160]}"})
    return items


def apply_in_place_change(html: str, prompt: str) -> str:
    """Visible in-app edit: banner on the live product, not a new app."""
    cleaned = (prompt or "").strip()
    if not cleaned or not html:
        return html
    note = escape(cleaned[:220])
    banner = (
        '<aside class="botz-change" id="botz-change">'
        f"<strong>Change applied</strong> {note}</aside>"
    )
    css = (
        "<style id='botz-change-css'>"
        ".botz-change{position:sticky;top:0;z-index:5;padding:10px 16px;"
        "background:#1c1712;color:#f4efe4;font:14px/1.4 ui-sans-serif,system-ui,sans-serif;}"
        ".botz-change strong{margin-right:8px;font-family:Palatino,Georgia,serif;}"
        "</style>"
    )
    out = html
    if "id='botz-change-css'" not in out and 'id="botz-change-css"' not in out:
        if "</head>" in out:
            out = out.replace("</head>", css + "</head>", 1)
        else:
            out = css + out
    if 'id="botz-change"' in out:
        out = re.sub(
            r'<aside class="botz-change"[^>]*>[\s\S]*?</aside>',
            banner,
            out,
            count=1,
        )
        return out
    if re.search(r"<body[^>]*>", out, re.I):
        return re.sub(r"(<body[^>]*>)", r"\1" + banner, out, count=1, flags=re.I)
    return banner + out


def fallback_app(
    *,
    title: str,
    summary: str,
    pages: list[dict],
    prompt: str,
    schema: str = "",
    api: str = "",
    routes: list[dict] | None = None,
    edits: list[str] | None = None,
) -> str:
    """Eight-screen full-stack product: hash routes, seed data, App/API/Data."""
    safe_title = escape(title or "Untitled")
    page_list = _pages(pages)
    edit_list = [str(item).strip() for item in (edits or []) if str(item).strip()]
    payload = {
        "title": title or "Untitled",
        "summary": summary or "",
        "pages": page_list,
        "schema": _schema_text(schema),
        "routes": _routes(api, routes),
        "records": _seed_records(title, prompt),
        "people": _seed_people(),
        "activity": _seed_activity(title or "Untitled", edit_list),
        "edits": edit_list,
    }
    payload_json = json.dumps(payload).replace("<", "\\u003c")
    html = SHELL_PATH.read_text(encoding="utf-8")
    html = html.replace("__TITLE__", safe_title)
    html = html.replace("__PAYLOAD__", payload_json)
    token_keys = {
        "PAPER": "paper",
        "INK": "ink",
        "MUTED": "muted",
        "LINE": "line",
        "ACCENT": "accent",
        "DANGER": "danger",
        "CARD": "card",
        "DISPLAY": "display",
        "UI": "ui",
    }
    for placeholder, key in token_keys.items():
        html = html.replace(f"__TOKEN_{placeholder}__", str(TOKENS[key]))
    return html


def compose_preview(
    *,
    title: str,
    summary: str,
    pages: list[dict],
    prompt: str,
    contributions: list[dict],
    files: dict[str, str] | None = None,
    routes: list[dict] | None = None,
    edits: list[str] | None = None,
) -> str:
    files = files or {}
    schema = _schema_text(files.get("schema.sql") or "")
    api = files.get("api.json") or files.get("architecture.md") or ""
    candidate = files.get("index.html") or last_builder_html(contributions)
    css = files.get("styles.css") or ""
    page_list = _pages(pages)
    if candidate and is_deep_app(candidate, page_list):
        html = candidate
        if css and "</head>" in html:
            html = html.replace("</head>", f"<style>{css}</style></head>", 1)
    else:
        html = fallback_app(
            title=title,
            summary=summary,
            pages=page_list,
            prompt=prompt,
            schema=schema,
            api=api,
            routes=routes,
            edits=edits,
        )
    if edits:
        html = apply_in_place_change(html, edits[-1])
    return html


def choose_preview_html(
    *,
    title: str,
    summary: str,
    pages: list[dict],
    prompt: str,
    contributions: list[dict],
    candidate: str | None = None,
    files: dict[str, str] | None = None,
    routes: list[dict] | None = None,
    edits: list[str] | None = None,
) -> str:
    merged = dict(files or {})
    if candidate:
        merged["index.html"] = candidate
    return compose_preview(
        title=title,
        summary=summary,
        pages=pages,
        prompt=prompt,
        contributions=contributions,
        files=merged,
        routes=routes,
        edits=edits,
    )


def thread_to_text(messages: list[dict[str, Any]]) -> str:
    if not messages:
        return "(Crew thread is empty.)"
    blocks = []
    for item in messages:
        name = item.get("name") or item.get("role") or "agent"
        role = item.get("role") or ""
        body = item.get("content") or ""
        blocks.append(f"[{role} · {name}]\n{body}")
    return "\n\n".join(blocks)
