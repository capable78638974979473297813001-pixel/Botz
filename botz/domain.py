"""Domain types for users, plans, conversations, and the rest of the desk."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

PlanId = Literal["starter", "pro", "enterprise"]
MessageRole = Literal["user", "assistant"]
MessageVia = Literal["type", "voice"]


@dataclass(frozen=True)
class User:
    id: str
    email: str
    password_hash: str
    plan: PlanId
    created_at: str
    display_name: str = ""
    default_model: str = ""


@dataclass(frozen=True)
class Settings:
    user_id: str
    display_name: str
    default_model: str
    voice_input: bool
    speak_replies: bool


@dataclass(frozen=True)
class Plan:
    id: PlanId
    name: str
    price_usd: int
    blurb: str
    max_bots: int | None
    max_monthly_builds: int | None
    allowed_models: tuple[str, ...] | None
    features: tuple[str, ...]


@dataclass(frozen=True)
class Conversation:
    id: str
    user_id: str
    model_id: str
    title: str
    created_at: str
    updated_at: str
    archived_at: str | None = None


@dataclass(frozen=True)
class Message:
    id: str
    conversation_id: str
    role: MessageRole
    content: str
    via: MessageVia
    created_at: str


@dataclass(frozen=True)
class Invoice:
    id: str
    user_id: str
    plan: PlanId
    amount_usd: int
    period: str
    note: str
    created_at: str


@dataclass(frozen=True)
class Notice:
    id: str
    user_id: str
    title: str
    body: str
    created_at: str
    read_at: str | None = None


@dataclass(frozen=True)
class CustomModel:
    id: str
    user_id: str
    model_id: str
    label: str
    created_at: str


@dataclass(frozen=True)
class ContactNote:
    id: str
    email: str
    body: str
    created_at: str


class StoreError(RuntimeError):
    """Persistence error."""


class DuplicateUserError(StoreError):
    """An account with that email already exists."""


class NotFoundError(StoreError):
    """Record was not found."""


class AuthError(RuntimeError):
    """Invalid credentials or session."""


class PlanLimitError(RuntimeError):
    """The user's plan does not allow this action."""
