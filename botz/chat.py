"""Conversations with Botz, answered by OpenRouter."""

from __future__ import annotations

from botz.config import ConfigError
from botz.domain import Message, User
from botz.llm import complete
from botz.plans import assert_can_talk, assert_model_allowed, get_plan
from botz import store

INSTRUCTIONS = (
    "You are Botz. You sit across a counter from one person. "
    "Answer what they just said. Be direct. "
    "Do not pitch a product, list features, or introduce yourself as an AI "
    "unless they ask."
)


def _default_invoke(instructions: str, prompt: str, model_id: str) -> str:
    return complete(instructions, prompt, model_id, max_tokens=1024, timeout=45)


def _history_prompt(messages: list[Message]) -> str:
    lines: list[str] = []
    for msg in messages:
        who = "You" if msg.role == "user" else "Botz"
        lines.append(f"{who}: {msg.content}")
    lines.append("Botz:")
    return "\n\n".join(lines)


def thread_for(user: User, conversation_id: str | None = None) -> dict:
    if conversation_id:
        convo = store.get_conversation_for_user(conversation_id, user.id)
    else:
        convo = store.get_or_create_conversation(user.id)
    return {
        "conversation": convo,
        "messages": store.list_messages(convo.id),
        "conversations": store.list_conversations(user.id),
    }


def start_thread(user: User, model_id: str | None = None) -> dict:
    plan = get_plan(user.plan)
    chosen = assert_model_allowed(plan, model_id)
    convo = store.create_conversation(user.id, model_id=chosen)
    return {
        "conversation": convo,
        "messages": store.list_messages(convo.id),
        "conversations": store.list_conversations(user.id),
    }


def talk(
    user: User,
    text: str,
    *,
    via: str = "type",
    model_id: str | None = None,
    conversation_id: str | None = None,
    invoke=None,
) -> dict:
    cleaned = (text or "").strip()
    if not cleaned:
        raise ValueError("Say something.")
    spoken = via if via in {"type", "voice"} else "type"
    plan = get_plan(user.plan)
    assert_can_talk(plan, store.count_user_messages_this_month(user.id))
    chosen = assert_model_allowed(plan, model_id)
    if conversation_id:
        convo = store.get_conversation_for_user(conversation_id, user.id)
    else:
        convo = store.get_or_create_conversation(user.id, model_id=chosen)
    if model_id:
        convo = store.set_conversation_model(convo.id, chosen)
    prior = store.list_messages(convo.id)
    user_msg = store.add_message(convo.id, "user", cleaned, via=spoken)  # type: ignore[arg-type]
    prompt = _history_prompt([*prior, user_msg])
    fn = invoke or _default_invoke
    try:
        reply_text = (fn(INSTRUCTIONS, prompt, convo.model_id) or "").strip()
    except ConfigError:
        raise
    if not reply_text:
        reply_text = "I didn't catch that."
    bot_msg = store.add_message(convo.id, "assistant", reply_text, via=spoken)  # type: ignore[arg-type]
    used = store.count_user_messages_this_month(user.id)
    store.maybe_usage_notice(user.id, used, plan.max_monthly_builds)
    return {
        "conversation": store.get_conversation(convo.id),
        "user": user_msg,
        "reply": bot_msg,
        "messages": store.list_messages(convo.id),
        "conversations": store.list_conversations(user.id),
    }
