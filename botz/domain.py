"""Domain types for users, plans, and conversations."""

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


@dataclass(frozen=True)
class Message:
    id: str
    conversation_id: str
    role: MessageRole
    content: str
    via: MessageVia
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
