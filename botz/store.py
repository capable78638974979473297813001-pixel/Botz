"""SQLite persistence for agents and tasks."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from botz.config import db_path
from botz.domain import Agent, DuplicateAgentError, NotFoundError, Task, TaskStatus

_SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    instructions TEXT NOT NULL,
    model_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    prompt TEXT NOT NULL,
    status TEXT NOT NULL,
    result TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    FOREIGN KEY (agent_id) REFERENCES agents(id)
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _connect(path: str | Path | None = None) -> sqlite3.Connection:
    db = Path(path or db_path())
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(_SCHEMA)
    return conn


def _agent_from_row(row: sqlite3.Row) -> Agent:
    return Agent(
        id=row["id"],
        name=row["name"],
        instructions=row["instructions"],
        model_id=row["model_id"],
        created_at=row["created_at"],
    )


def _task_from_row(row: sqlite3.Row) -> Task:
    return Task(
        id=row["id"],
        agent_id=row["agent_id"],
        prompt=row["prompt"],
        status=row["status"],  # type: ignore[arg-type]
        result=row["result"],
        error=row["error"],
        created_at=row["created_at"],
        completed_at=row["completed_at"],
    )


def create_agent(name: str, instructions: str, model_id: str) -> Agent:
    agent = Agent(
        id=_new_id(),
        name=name.strip(),
        instructions=instructions.strip(),
        model_id=model_id.strip(),
        created_at=_now(),
    )
    if not agent.name:
        raise ValueError("Agent name is required.")
    if not agent.instructions:
        raise ValueError("Agent instructions are required.")
    if not agent.model_id:
        raise ValueError("Model id is required.")
    with _connect() as conn:
        try:
            conn.execute(
                """
                INSERT INTO agents (id, name, instructions, model_id, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    agent.id,
                    agent.name,
                    agent.instructions,
                    agent.model_id,
                    agent.created_at,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise DuplicateAgentError(
                f"An agent named {agent.name!r} already exists."
            ) from exc
    return agent


def list_agents() -> list[Agent]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM agents ORDER BY created_at DESC"
        ).fetchall()
    return [_agent_from_row(row) for row in rows]


def get_agent(agent_id: str) -> Agent:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM agents WHERE id = ?", (agent_id,)
        ).fetchone()
    if row is None:
        raise NotFoundError(f"Agent {agent_id!r} not found.")
    return _agent_from_row(row)


def create_task(agent_id: str, prompt: str) -> Task:
    get_agent(agent_id)
    cleaned = prompt.strip()
    if not cleaned:
        raise ValueError("Task prompt is required.")
    task = Task(
        id=_new_id(),
        agent_id=agent_id,
        prompt=cleaned,
        status="pending",
        result=None,
        error=None,
        created_at=_now(),
        completed_at=None,
    )
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO tasks (
                id, agent_id, prompt, status, result, error, created_at, completed_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task.id,
                task.agent_id,
                task.prompt,
                task.status,
                task.result,
                task.error,
                task.created_at,
                task.completed_at,
            ),
        )
    return task


def list_tasks(agent_id: str | None = None) -> list[Task]:
    with _connect() as conn:
        if agent_id is None:
            rows = conn.execute(
                "SELECT * FROM tasks ORDER BY created_at DESC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM tasks WHERE agent_id = ? ORDER BY created_at DESC",
                (agent_id,),
            ).fetchall()
    return [_task_from_row(row) for row in rows]


def get_task(task_id: str) -> Task:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
    if row is None:
        raise NotFoundError(f"Task {task_id!r} not found.")
    return _task_from_row(row)


def set_task_status(
    task_id: str,
    status: TaskStatus,
    *,
    result: str | None = None,
    error: str | None = None,
) -> Task:
    get_task(task_id)
    completed_at = _now() if status in {"completed", "failed"} else None
    with _connect() as conn:
        conn.execute(
            """
            UPDATE tasks
            SET status = ?, result = ?, error = ?, completed_at = ?
            WHERE id = ?
            """,
            (status, result, error, completed_at, task_id),
        )
    return get_task(task_id)
