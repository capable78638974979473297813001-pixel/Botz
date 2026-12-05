"""Domain types for users, plans, apps, agents, and tasks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

TaskStatus = Literal["pending", "running", "completed", "failed"]
AppStatus = Literal["pending", "running", "completed", "failed"]
PlanId = Literal["starter", "pro", "enterprise"]
RosterKind = Literal["full"]


@dataclass(frozen=True)
class User:
    id: str
    email: str
    password_hash: str
    plan: PlanId
    created_at: str


@dataclass(frozen=True)
class Role:
    id: str
    label: str
    instructions: str


@dataclass(frozen=True)
class Plan:
    id: PlanId
    name: str
    price_usd: int
    blurb: str
    max_bots: int | None
    max_monthly_builds: int | None
    allowed_models: tuple[str, ...] | None
    roster: RosterKind
    features: tuple[str, ...]


@dataclass(frozen=True)
class Agent:
    id: str
    user_id: str
    app_id: str | None
    name: str
    role: str
    instructions: str
    model_id: str
    created_at: str


@dataclass(frozen=True)
class Task:
    id: str
    agent_id: str
    prompt: str
    status: TaskStatus
    result: str | None
    error: str | None
    created_at: str
    completed_at: str | None


@dataclass(frozen=True)
class App:
    id: str
    user_id: str
    prompt: str
    title: str | None
    model_id: str
    status: AppStatus
    spec: str | None
    preview_html: str | None
    error: str | None
    created_at: str
    completed_at: str | None
    share_token: str | None = None
    brand_json: str | None = None


@dataclass(frozen=True)
class AppVersion:
    id: str
    app_id: str
    label: str
    spec: str | None
    preview_html: str | None
    files_json: str
    created_at: str


class StoreError(RuntimeError):
    """Persistence error."""


class DuplicateAgentError(StoreError):
    """An agent with that name already exists for this user."""


class DuplicateUserError(StoreError):
    """An account with that email already exists."""


class NotFoundError(StoreError):
    """Record was not found."""


class AuthError(RuntimeError):
    """Invalid credentials or session."""


class PlanLimitError(RuntimeError):
    """The user's plan does not allow this action."""


class LockBusyError(RuntimeError):
    """Another bot already holds the exclusive lock on this path."""

    def __init__(self, path: str, holder_id: str):
        self.path = path
        self.holder_id = holder_id
        super().__init__(
            f"Path {path!r} is locked by bot {holder_id}. Wait or reassign."
        )


class RoleViolationError(RuntimeError):
    """A bot tried to do work outside its assigned role."""

    def __init__(self, role: str, path: str, owner_role: str | None = None):
        self.role = role
        self.path = path
        self.owner_role = owner_role
        owned = f"; that file belongs to {owner_role}" if owner_role else ""
        super().__init__(
            f"{role} cannot edit {path}{owned}. Reassign to the owning role."
        )


@dataclass(frozen=True)
class FileLock:
    app_id: str
    path: str
    holder_id: str
    claimed_at: str


@dataclass(frozen=True)
class AppFile:
    app_id: str
    path: str
    content: str
    updated_by: str | None
    updated_at: str


@dataclass(frozen=True)
class FileWrite:
    path: str
    status: Literal["wrote", "reassigned", "rejected"]
    writer_id: str | None
    owner_role: str | None = None
    reason: str = ""
