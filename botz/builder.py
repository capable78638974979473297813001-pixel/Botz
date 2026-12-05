"""Orchestrate an app build: enforce plan limits, then run the LangGraph crew."""

from __future__ import annotations

import json

from botz.config import ConfigError
from botz.domain import App, PlanLimitError, User
from botz.graph import InvokeFn, run_app_builder, run_app_edit
from botz.plans import assert_can_build, assert_model_allowed, get_plan
from botz.preview import fallback_app
from botz.product import derive_product
from botz.voice import run_group_talk
from botz import store


def _unique_preview(prompt: str, title: str = "", summary: str = "") -> tuple[str, str, str]:
    product = derive_product(prompt, title)
    chosen_title = title or str(product["title"])
    chosen_summary = summary or str(product["summary"])
    html = fallback_app(
        title=chosen_title,
        summary=chosen_summary,
        pages=list(product["pages"]),
        prompt=prompt,
        schema=str(product["schema"]),
        routes=list(product["routes"]),
    )
    return chosen_title, chosen_summary, html


def _fallback_spec(prompt: str, title: str, summary: str, extra: dict | None = None) -> str:
    product = derive_product(prompt, title)
    spec = {
        "title": title,
        "summary": summary,
        "pages": product["pages"],
        "entities": product["entities"],
        "routes": product["routes"],
        "product": {
            "id": "derived",
            "digest": product.get("digest"),
            "noun": product.get("noun"),
            "plural": product.get("plural"),
            "layout": product.get("layout"),
            "accent": product.get("accent"),
        },
        "edits": [],
        "stages": ["planned", "spawned", "built", "assembled"],
        "fallback": True,
    }
    if extra:
        spec.update(extra)
    return json.dumps(spec, indent=2)


def build_app(
    user: User,
    prompt: str,
    model_id: str | None = None,
    *,
    invoke_llm: InvokeFn | None = None,
) -> App:
    """Create an app and run the multi-agent builder under the user's plan.

    PlanLimitError (model / monthly cap) may raise before a row is stored.
    After create_app, the user always gets a unique completed preview.
    """
    plan = get_plan(user.plan)
    chosen = assert_model_allowed(plan, model_id)
    assert_can_build(plan, store.count_apps_this_month(user.id))
    app = store.create_app(user.id, prompt, chosen)
    store.set_app_status(app.id, "running")
    title, summary, html = _unique_preview(prompt)
    spec = _fallback_spec(prompt, title, summary)
    error = None
    try:
        result = run_app_builder(
            user, app.id, app.prompt, chosen, invoke_llm=invoke_llm
        )
        title = result.get("title") or title
        html = result.get("preview_html") or html
        spec = result.get("spec_json") or spec
    except ConfigError as exc:
        error = str(exc)
    except PlanLimitError as exc:
        store.set_app_status(app.id, "failed", error=str(exc))
        raise
    except Exception as exc:
        error = f"Model call failed: {exc}"
    if not html:
        title, summary, html = _unique_preview(prompt, title)
        spec = spec or _fallback_spec(prompt, title, summary)
    updated = store.set_app_status(
        app.id,
        "completed",
        title=title or "Untitled app",
        spec=spec,
        preview_html=html,
        error=error,
    )
    store.snapshot_version(updated.id, "generate")
    return updated


def edit_app(
    user: User,
    app_id: str,
    prompt: str,
    *,
    invoke_llm: InvokeFn | None = None,
) -> App:
    """In-place edit of a live app. Does not create a new app row."""
    cleaned = prompt.strip()
    if not cleaned:
        raise ValueError("Describe what to change.")
    app = store.get_app(app_id)
    if app.user_id != user.id:
        raise PlanLimitError("That app is not on this account.")
    store.set_app_status(app.id, "running")
    try:
        result = run_app_edit(user, app.id, cleaned, invoke_llm=invoke_llm)
    except ConfigError as exc:
        store.set_app_status(app.id, "failed", error=str(exc))
        raise
    except Exception as exc:
        store.set_app_status(app.id, "failed", error=f"Model call failed: {exc}")
        raise
    updated = store.set_app_status(
        app.id,
        "completed",
        title=result.get("title") or app.title,
        spec=result.get("spec_json"),
        preview_html=result.get("preview_html") or app.preview_html,
    )
    store.snapshot_version(updated.id, "edit")
    return updated


def talk_to_crew(
    user: User,
    app_id: str,
    transcript: str,
    *,
    invoke_llm: InvokeFn | None = None,
) -> dict:
    """Group voice: every bot on the app answers the same spoken turn."""
    return run_group_talk(user, app_id, transcript, invoke_llm=invoke_llm)
