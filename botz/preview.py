"""Compose a full-stack preview (App + API + Data) with a human UI."""

from __future__ import annotations

import json
import re
from html import escape
from typing import Any

from botz.design import TOKENS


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


def fallback_app(
    *,
    title: str,
    summary: str,
    pages: list[dict],
    prompt: str,
    schema: str = "",
    api: str = "",
) -> str:
    """Full-stack product UI: rail, workspace, API, data — not a landing page."""
    safe_title = escape(title or "Untitled")
    safe_summary = escape(summary or "")
    page_list = pages or [
        {"name": "Records", "purpose": "Primary workspace."},
        {"name": "API", "purpose": "Backend routes."},
        {"name": "Data", "purpose": "Schema and rows."},
    ]
    pages_json = json.dumps(
        [
            {
                "name": str(item.get("name") or "Page"),
                "purpose": str(item.get("purpose") or ""),
            }
            for item in page_list
            if isinstance(item, dict)
        ]
    )
    schema_js = json.dumps(schema or "CREATE TABLE records (id TEXT PRIMARY KEY, title TEXT, notes TEXT);")
    api_js = json.dumps(
        api
        or '[{"method":"GET","path":"/api/records","purpose":"List"},'
        '{"method":"POST","path":"/api/records","purpose":"Create"},'
        '{"method":"DELETE","path":"/api/records/:id","purpose":"Remove"}]'
    )
    paper = TOKENS["paper"]
    ink = TOKENS["ink"]
    muted = TOKENS["muted"]
    line = TOKENS["line"]
    accent = TOKENS["accent"]
    danger = TOKENS["danger"]
    card = TOKENS["card"]
    display = TOKENS["display"]
    ui = TOKENS["ui"]
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_title}</title>
  <style>
    :root {{
      --paper: {paper}; --ink: {ink}; --muted: {muted}; --line: {line};
      --accent: {accent}; --danger: {danger}; --card: {card};
    }}
    * {{ box-sizing: border-box; }}
    html, body {{ height: 100%; }}
    body {{
      margin: 0;
      background: var(--paper);
      color: var(--ink);
      font-family: {ui};
      font-size: 15px;
      line-height: 1.5;
    }}
    h1, h2, .brand-type {{
      font-family: {display};
      font-weight: 500;
      letter-spacing: -0.02em;
    }}
    .shell {{
      display: grid;
      grid-template-columns: 232px 1fr;
      min-height: 100%;
    }}
    aside {{
      padding: 28px 22px;
      border-right: 1px solid var(--line);
      background: var(--card);
    }}
    .mark {{
      font-family: {display};
      font-size: 13px;
      letter-spacing: 0.16em;
      text-transform: uppercase;
      color: var(--accent);
      margin: 0 0 18px;
    }}
    aside h1 {{ font-size: 28px; line-height: 1.15; margin: 0 0 8px; }}
    aside p {{ color: var(--muted); margin: 0 0 28px; font-size: 14px; }}
    .rail button {{
      display: block; width: 100%; text-align: left;
      font: inherit; background: none; border: 0; color: var(--ink);
      padding: 10px 0; cursor: pointer; border-bottom: 1px solid var(--line);
    }}
    .rail button.active {{ color: var(--accent); }}
    main {{ padding: 32px 40px 48px; }}
    .tabs {{ display: flex; gap: 8px; margin-bottom: 24px; }}
    .tabs button {{
      font: inherit; font-size: 13px; letter-spacing: 0.08em;
      text-transform: uppercase; border: 1px solid var(--line);
      background: transparent; padding: 8px 14px; cursor: pointer;
    }}
    .tabs button.active {{ background: var(--accent); color: {paper}; border-color: var(--accent); }}
    table {{ width: 100%; border-collapse: collapse; }}
    th, td {{ text-align: left; padding: 14px 16px; border-bottom: 1px solid var(--line); }}
    th {{ font-size: 12px; letter-spacing: 0.08em; text-transform: uppercase; color: var(--muted); }}
    form {{ display: grid; grid-template-columns: 1fr 1fr auto; gap: 12px; margin: 0 0 24px; align-items: end; }}
    label {{ font-size: 12px; letter-spacing: 0.06em; text-transform: uppercase; color: var(--muted); }}
    input {{
      width: 100%; font: inherit; padding: 12px 14px; margin-top: 6px;
      border: 1px solid var(--line); background: var(--card); color: var(--ink);
    }}
    .go {{
      font: inherit; background: var(--accent); color: {paper};
      border: 0; padding: 12px 18px; cursor: pointer;
    }}
    .kill {{ font: inherit; border: 0; background: none; color: var(--danger); cursor: pointer; }}
    pre {{
      white-space: pre-wrap; background: var(--card); border: 1px solid var(--line);
      padding: 16px; font-size: 13px;
    }}
    .route {{
      display: grid; grid-template-columns: 72px 1fr; gap: 12px;
      padding: 12px 0; border-bottom: 1px solid var(--line);
    }}
    .method {{ font-size: 12px; letter-spacing: 0.08em; color: var(--accent); }}
    .empty {{ color: var(--muted); padding: 16px 0; }}
    .pane {{ display: none; }}
    .pane.show {{ display: block; }}
  </style>
</head>
<body>
  <div class="shell">
    <aside>
      <p class="mark">Full-stack</p>
      <h1>{safe_title}</h1>
      <p>{safe_summary}</p>
      <nav class="rail" id="rail"></nav>
    </aside>
    <main>
      <div class="tabs">
        <button type="button" class="active" data-pane="app">App</button>
        <button type="button" data-pane="api">API</button>
        <button type="button" data-pane="data">Data</button>
      </div>
      <section class="pane show" id="pane-app">
        <form id="add">
          <label>Title<input name="title" required /></label>
          <label>Notes<input name="notes" /></label>
          <button class="go" type="submit">Save record</button>
        </form>
        <table>
          <thead><tr><th>Title</th><th>Notes</th><th></th></tr></thead>
          <tbody id="rows"></tbody>
        </table>
      </section>
      <section class="pane" id="pane-api">
        <div id="routes"></div>
      </section>
      <section class="pane" id="pane-data">
        <h2 class="brand-type">Schema</h2>
        <pre id="schema"></pre>
        <p class="empty">Rows persist in this preview’s data layer.</p>
      </section>
    </main>
  </div>
  <script>
    const pages = {pages_json};
    const schema = {schema_js};
    let routes = {api_js};
    if (typeof routes === "string") {{
      try {{ routes = JSON.parse(routes); }} catch (e) {{
        routes = [{{ method: "GET", path: "/api/records", purpose: routes }}];
      }}
    }}
    const key = "botz-data:" + location.pathname;
    const state = JSON.parse(localStorage.getItem(key) || "{{}}");
    state.page = state.page || (pages[0] && pages[0].name) || "Records";
    state.items = state.items || [];
    function save() {{ localStorage.setItem(key, JSON.stringify(state)); }}
    function showPane(id) {{
      document.querySelectorAll(".pane").forEach(function (el) {{ el.classList.remove("show"); }});
      document.querySelectorAll(".tabs button").forEach(function (el) {{
        el.classList.toggle("active", el.dataset.pane === id);
      }});
      document.getElementById("pane-" + id).classList.add("show");
    }}
    document.querySelectorAll(".tabs button").forEach(function (btn) {{
      btn.addEventListener("click", function () {{ showPane(btn.dataset.pane); }});
    }});
    const rail = document.getElementById("rail");
    pages.forEach(function (page) {{
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = page.name;
      btn.addEventListener("click", function () {{
        state.page = page.name;
        save();
        render();
      }});
      rail.appendChild(btn);
    }});
    function render() {{
      rail.querySelectorAll("button").forEach(function (btn) {{
        btn.classList.toggle("active", btn.textContent === state.page);
      }});
      const rows = document.getElementById("rows");
      const items = state.items.filter(function (item) {{ return item.page === state.page; }});
      rows.innerHTML = items.length ? items.map(function (item) {{
        return "<tr><td>" + item.title + "</td><td>" + (item.notes || "") +
          "</td><td><button class='kill' data-id='" + item.id + "'>Remove</button></td></tr>";
      }}).join("") : "<tr><td class='empty' colspan='3'>No rows yet.</td></tr>";
      rows.querySelectorAll(".kill").forEach(function (btn) {{
        btn.addEventListener("click", function () {{
          state.items = state.items.filter(function (item) {{ return item.id !== btn.dataset.id; }});
          save();
          render();
        }});
      }});
    }}
    document.getElementById("add").addEventListener("submit", function (event) {{
      event.preventDefault();
      const form = event.target;
      state.items.push({{
        id: String(Date.now()),
        page: state.page,
        title: form.title.value.trim(),
        notes: form.notes.value.trim()
      }});
      form.reset();
      save();
      render();
    }});
    document.getElementById("schema").textContent = schema;
    document.getElementById("routes").innerHTML = (Array.isArray(routes) ? routes : []).map(function (route) {{
      return "<div class='route'><div class='method'>" + (route.method || "GET") +
        "</div><div><strong>" + (route.path || "") + "</strong><div class='empty'>" +
        (route.purpose || "") + "</div></div></div>";
    }}).join("") || "<p class='empty'>No routes yet.</p>";
    render();
  </script>
</body>
</html>
"""


def compose_preview(
    *,
    title: str,
    summary: str,
    pages: list[dict],
    prompt: str,
    contributions: list[dict],
    files: dict[str, str] | None = None,
) -> str:
    files = files or {}
    schema = files.get("schema.sql") or ""
    api = files.get("api.json") or files.get("architecture.md") or ""
    candidate = files.get("index.html") or last_builder_html(contributions)
    css = files.get("styles.css") or ""
    if candidate and looks_like_app(candidate):
        if css and "</head>" in candidate:
            candidate = candidate.replace("</head>", f"<style>{css}</style></head>", 1)
        return candidate
    return fallback_app(
        title=title,
        summary=summary,
        pages=pages,
        prompt=prompt,
        schema=schema,
        api=api,
    )


def choose_preview_html(
    *,
    title: str,
    summary: str,
    pages: list[dict],
    prompt: str,
    contributions: list[dict],
    candidate: str | None = None,
    files: dict[str, str] | None = None,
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
