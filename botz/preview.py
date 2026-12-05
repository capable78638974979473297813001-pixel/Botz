"""Compose a unique full-stack preview (App + API + Data) with a human UI."""

from __future__ import annotations

import json
import re
from html import escape
from pathlib import Path
from typing import Any

from botz.product import derive_product, generic_pages, generic_routes

SHELL_PATH = Path(__file__).parent / "shells" / "fullstack.html"

GENERIC_MARKERS = (
    "welcome to your app",
    "get started in seconds",
    "lorem ipsum",
    "emoji feature",
    "ada morse",
    "morning pottery",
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


def extract_html(text: str) -> str:
    cleaned = (text or "").strip()
    fenced = re.search(r"```(?:html)?\s*([\s\S]*?)```", cleaned, re.I)
    if fenced:
        cleaned = fenced.group(1).strip()
    start = re.search(r"(?:<!DOCTYPE html>|<html\b)", cleaned, re.I)
    if start:
        cleaned = cleaned[start.start() :]
    end = re.search(r"</html\s*>", cleaned, re.I)
    if end:
        cleaned = cleaned[: end.end()]
    return cleaned.strip()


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
    controls = (
        lower.count("<button")
        + lower.count("<input")
        + lower.count("<form")
        + lower.count("<textarea")
        + lower.count("<select")
    )
    if hits >= 3:
        return True
    if "location.hash" in html or "hashchange" in lower:
        return True
    if html.count("data-page") >= 3:
        return True
    if "localstorage" in lower and controls >= 3 and len(html) >= 800:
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


def _pages(pages: list[dict] | None, product: dict[str, Any]) -> list[dict[str, str]]:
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
        return [dict(page) for page in product["pages"]]
    return cleaned


def _schema_text(raw: str, product: dict[str, Any]) -> str:
    text = (raw or "").strip()
    if "create table" in text.lower():
        return text
    return str(product["schema"])


def _routes(api: str, routes: list[dict] | None, product: dict[str, Any]) -> list[dict[str, str]]:
    if routes and not generic_routes(routes):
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
                return _routes("", parsed, product)
        except json.JSONDecodeError:
            return [{"method": "GET", "path": product["routes"][0]["path"], "purpose": api[:180]}]
    return [dict(item) for item in product["routes"]]


def _seed_activity(title: str, edits: list[str], product: dict[str, Any]) -> list[dict[str, str]]:
    people = product.get("people") or []
    records = product.get("records") or []
    first = people[0]["name"] if people else "You"
    second = people[1]["name"] if len(people) > 1 else first
    rec0 = str((records[0] or {}).get("title") if records else title) or title
    rec1 = str((records[1] or {}).get("title") if len(records) > 1 else rec0) or rec0
    plural = product.get("plural") or "records"
    items = [
        {"at": "today", "text": f"{first} opened {rec0}."},
        {"at": "today", "text": f"{second} updated {rec1}."},
        {"at": "yesterday", "text": f"{title} started with {plural}."},
        {"at": "yesterday", "text": (product.get("summary") or title)[:120]},
    ]
    for edit in edits:
        items.insert(0, {"at": "just now", "text": edit.strip()[:160]})
    return items


_EDIT_SKIP = frozenset(
    "make with from that this have into home page add want please just then "
    "also the app change update edit".split()
)


def edit_visible(html: str, prompt: str) -> bool:
    """True when the live HTML already carries the user's edit."""
    words = [
        word
        for word in re.findall(r"[a-z0-9]{4,}", (prompt or "").lower())
        if word not in _EDIT_SKIP
    ]
    if not words:
        return False
    text = (html or "").lower()
    hits = sum(1 for word in words[:8] if word in text)
    return hits >= min(2, len(words))


def apply_in_place_change(html: str, prompt: str) -> str:
    """Last-resort note when the builder did not rewrite the live HTML."""
    cleaned = (prompt or "").strip()
    if not cleaned or not html:
        return html
    if edit_visible(html, cleaned):
        return html
    note = escape(cleaned[:220])
    banner = f'<aside class="botz-change" id="botz-change">{note}</aside>'
    css = (
        "<style id='botz-change-css'>"
        ".botz-change{position:sticky;top:0;z-index:5;padding:10px 18px;"
        "background:#FFE9C8;color:#2A241C;border-bottom:1px solid #E6DCCE;"
        "font:14px/1.45 ui-rounded,ui-sans-serif,system-ui,sans-serif;}"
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
    """Unique eight-screen product derived from the prompt — never a canned kit."""
    product = derive_product(prompt, title)
    safe_title = escape(title or product["title"] or "Untitled")
    page_list = product["pages"] if generic_pages(pages) else _pages(pages, product)
    edit_list = [str(item).strip() for item in (edits or []) if str(item).strip()]
    schema_text = _schema_text(schema, product)
    route_list = _routes(api, routes, product)
    payload = {
        "title": title or product["title"] or "Untitled",
        "summary": summary or product["summary"] or "",
        "pages": page_list,
        "schema": schema_text,
        "routes": route_list,
        "records": product["records"],
        "people": product["people"],
        "activity": _seed_activity(title or product["title"], edit_list, product),
        "edits": edit_list,
        "noun": product["noun"],
        "plural": product["plural"],
        "listSlug": product["list_slug"],
        "detailSlug": product["detail_slug"],
        "columns": product["columns"],
        "homeLabel": product["home_label"],
        "layout": product["layout"],
        "statuses": product.get("statuses") or ["open", "busy", "done"],
        "mark": product.get("noun") or "workspace",
    }
    payload_json = json.dumps(payload).replace("<", "\\u003c")
    html = SHELL_PATH.read_text(encoding="utf-8")
    html = html.replace("__TITLE__", safe_title)
    html = html.replace("__PAYLOAD__", payload_json)
    html = html.replace("__LAYOUT__", product["layout"])
    tokens = {
        "PAPER": product["paper"],
        "INK": product["ink"],
        "MUTED": product["muted"],
        "LINE": product["line"],
        "ACCENT": product["accent"],
        "DANGER": product["danger"],
        "CARD": product["card"],
        "DISPLAY": product["display"],
        "UI": 'ui-rounded, ui-sans-serif, "Segoe UI", system-ui, sans-serif',
    }
    for placeholder, value in tokens.items():
        html = html.replace(f"__TOKEN_{placeholder}__", str(value))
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
    product = derive_product(prompt, title)
    schema = _schema_text(files.get("schema.sql") or "", product)
    api = files.get("api.json") or files.get("architecture.md") or ""
    candidate = extract_html(files.get("index.html") or last_builder_html(contributions) or "")
    css = files.get("styles.css") or files.get("tokens.css") or ""
    page_list = _pages(pages, product)
    if candidate and is_deep_app(candidate, page_list):
        html = candidate
        if css:
            snippet = f"<style id='botz-crew-css'>{css}</style>"
            if "botz-crew-css" in html:
                html = re.sub(
                    r"<style id=['\"]botz-crew-css['\"]>[\s\S]*?</style>",
                    snippet,
                    html,
                    count=1,
                )
            elif "</head>" in html:
                html = html.replace("</head>", snippet + "</head>", 1)
            else:
                html = snippet + html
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
        last = str(edits[-1] or "").strip()
        if last and not edit_visible(html, last):
            html = apply_in_place_change(html, last)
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
