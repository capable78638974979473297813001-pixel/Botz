"""Orchestrate an app build: enforce plan limits, then run the LangGraph crew."""

from __future__ import annotations

from botz.config import ConfigError
from botz.domain import App, PlanLimitError, User
from botz.graph import InvokeFn, run_app_builder, run_app_edit
from botz.plans import assert_can_build, assert_model_allowed, get_plan
from botz.voice import run_group_talk
from botz import store


def build_app(
    user: User,
    prompt: str,
    model_id: str | None = None,
    *,
    invoke_llm: InvokeFn | None = None,
) -> App:
    """Create an app and run the multi-agent builder under the user's plan.

    PlanLimitError (model / monthly cap) may raise before a row is stored.
    Failures after create_app are recorded on the app, then re-raised.
    """
    plan = get_plan(user.plan)
    chosen = assert_model_allowed(plan, model_id)
    assert_can_build(plan, store.count_apps_this_month(user.id))
    app = store.create_app(user.id, prompt, chosen)
    store.set_app_status(app.id, "running")
    try:
        result = run_app_builder(
            user, app.id, app.prompt, chosen, invoke_llm=invoke_llm
        )
    except ConfigError as exc:
        store.set_app_status(app.id, "failed", error=str(exc))
        raise
    except PlanLimitError as exc:
        store.set_app_status(app.id, "failed", error=str(exc))
        raise
    except Exception as exc:
        store.set_app_status(app.id, "failed", error=f"Model call failed: {exc}")
        raise
    updated = store.set_app_status(
        app.id,
        "completed",
        title=result.get("title") or "Untitled app",
        spec=result.get("spec_json"),
        preview_html=result.get("preview_html"),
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
        preview_html=result.get("preview_html"),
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
