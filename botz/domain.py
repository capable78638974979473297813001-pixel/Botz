"""Minimal domain: a named Agent and a Task assigned to it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

TaskStatus = Literal["pending", "running", "completed", "failed"]


@dataclass(frozen=True)
class Agent:
    id: str
    name: str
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


class StoreError(RuntimeError):
    """Persistence error."""


class DuplicateAgentError(StoreError):
    """An agent with that name already exists."""


class NotFoundError(StoreError):
    """Agent or task was not found."""
