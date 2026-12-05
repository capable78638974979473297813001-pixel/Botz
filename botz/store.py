"""SQLite persistence for users, apps, agents, and tasks."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from botz.config import db_path
from botz.domain import (
    Agent,
    App,
    AppFile,
    AppStatus,
    AppVersion,
    DuplicateAgentError,
    DuplicateUserError,
    FileLock,
    LockBusyError,
    NotFoundError,
    PlanId,
    Task,
    TaskStatus,
    User,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    plan TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS apps (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    prompt TEXT NOT NULL,
    title TEXT,
    model_id TEXT NOT NULL,
    status TEXT NOT NULL,
    spec TEXT,
    preview_html TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    app_id TEXT,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    instructions TEXT NOT NULL,
    model_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id),
    FOREIGN KEY (app_id) REFERENCES apps(id),
    UNIQUE (user_id, name)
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

CREATE TABLE IF NOT EXISTS file_locks (
    app_id TEXT NOT NULL,
    path TEXT NOT NULL,
    holder_id TEXT NOT NULL,
    claimed_at TEXT NOT NULL,
    PRIMARY KEY (app_id, path)
);

CREATE TABLE IF NOT EXISTS app_files (
    app_id TEXT NOT NULL,
    path TEXT NOT NULL,
    content TEXT NOT NULL,
    updated_by TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (app_id, path)
);

CREATE TABLE IF NOT EXISTS app_versions (
    id TEXT PRIMARY KEY,
    app_id TEXT NOT NULL,
    label TEXT NOT NULL,
    spec TEXT,
    preview_html TEXT,
    files_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (app_id) REFERENCES apps(id)
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _month_start() -> str:
    now = datetime.now(timezone.utc)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat(
        timespec="seconds"
    )


def _connect(path: str | Path | None = None) -> sqlite3.Connection:
    db = Path(path or db_path())
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.executescript(_SCHEMA)
    _migrate(conn)
    conn.commit()
    return conn


def _table_cols(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _add_column(conn: sqlite3.Connection, table: str, name: str, ddl: str) -> None:
    if name not in _table_cols(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {ddl}")


def _migrate(conn: sqlite3.Connection) -> None:
    """Add columns that CREATE TABLE IF NOT EXISTS will not attach to old tables."""
    _add_column(conn, "apps", "share_token", "share_token TEXT")
    _add_column(conn, "apps", "brand_json", "brand_json TEXT")
    _add_column(conn, "agents", "user_id", "user_id TEXT")
    _add_column(conn, "agents", "app_id", "app_id TEXT")
    _add_column(conn, "agents", "role", "role TEXT DEFAULT 'builder'")
    if "role" in _table_cols(conn, "agents"):
        conn.execute(
            "UPDATE agents SET role = 'builder' WHERE role IS NULL OR role = ''"
        )
    first_user = conn.execute(
        "SELECT id FROM users ORDER BY created_at LIMIT 1"
    ).fetchone()
    if first_user:
        conn.execute(
            "UPDATE agents SET user_id = ? WHERE user_id IS NULL OR user_id = ''",
            (first_user["id"],),
        )


def _user_from_row(row: sqlite3.Row) -> User:
    return User(
        id=row["id"],
        email=row["email"],
        password_hash=row["password_hash"],
        plan=row["plan"],  # type: ignore[arg-type]
        created_at=row["created_at"],
    )


def _agent_from_row(row: sqlite3.Row) -> Agent:
    keys = row.keys()
    return Agent(
        id=row["id"],
        user_id=row["user_id"] if "user_id" in keys and row["user_id"] else "",
        app_id=row["app_id"] if "app_id" in keys else None,
        name=row["name"],
        role=(row["role"] if "role" in keys and row["role"] else "builder"),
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


def _app_from_row(row: sqlite3.Row) -> App:
    return App(
        id=row["id"],
        user_id=row["user_id"],
        prompt=row["prompt"],
        title=row["title"],
        model_id=row["model_id"],
        status=row["status"],  # type: ignore[arg-type]
        spec=row["spec"],
        preview_html=row["preview_html"],
        error=row["error"],
        created_at=row["created_at"],
        completed_at=row["completed_at"],
        share_token=row["share_token"] if "share_token" in row.keys() else None,
        brand_json=row["brand_json"] if "brand_json" in row.keys() else None,
    )


def create_user(email: str, password_hash: str, plan: PlanId) -> User:
    user = User(
        id=_new_id(),
        email=email,
        password_hash=password_hash,
        plan=plan,
        created_at=_now(),
    )
    with _connect() as conn:
        try:
            conn.execute(
                """
                INSERT INTO users (id, email, password_hash, plan, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user.id, user.email, user.password_hash, user.plan, user.created_at),
            )
        except sqlite3.IntegrityError as exc:
            raise DuplicateUserError(
                f"An account for {user.email!r} already exists."
            ) from exc
    return user


def get_user(user_id: str) -> User:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"User {user_id!r} not found.")
    return _user_from_row(row)


def rehydrate_user(user_id: str, email: str, plan: PlanId) -> User:
    """Recreate a signed-in user after an ephemeral SQLite wipe."""
    try:
        return get_user(user_id)
    except NotFoundError:
        pass
    try:
        return get_user_by_email(email)
    except NotFoundError:
        pass
    user = User(
        id=user_id,
        email=email,
        password_hash="pbkdf2_sha256$1$cmVoeWQ=$cmVoeWQ=",
        plan=plan,
        created_at=_now(),
    )
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO users (id, email, password_hash, plan, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user.id, user.email, user.password_hash, user.plan, user.created_at),
        )
    return user


def get_user_by_email(email: str) -> User:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if row is None:
        raise NotFoundError(f"No account for {email!r}.")
    return _user_from_row(row)


def set_user_plan(user_id: str, plan: PlanId) -> User:
    get_user(user_id)
    with _connect() as conn:
        conn.execute("UPDATE users SET plan = ? WHERE id = ?", (plan, user_id))
    return get_user(user_id)


def create_agent(
    user_id: str,
    name: str,
    instructions: str,
    model_id: str,
    role: str = "builder",
    app_id: str | None = None,
) -> Agent:
    get_user(user_id)
    if app_id:
        get_app(app_id)
    agent = Agent(
        id=_new_id(),
        user_id=user_id,
        app_id=app_id,
        name=name.strip(),
        role=role.strip(),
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
    if not agent.role:
        raise ValueError("Agent role is required.")
    with _connect() as conn:
        try:
            conn.execute(
                """
                INSERT INTO agents (
                    id, user_id, app_id, name, role, instructions, model_id, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    agent.id,
                    agent.user_id,
                    agent.app_id,
                    agent.name,
                    agent.role,
                    agent.instructions,
                    agent.model_id,
                    agent.created_at,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise DuplicateAgentError(
                f"An agent named {agent.name!r} already exists on this account."
            ) from exc
    return agent


def list_agents(user_id: str, app_id: str | None = None) -> list[Agent]:
    with _connect() as conn:
        if app_id is None:
            rows = conn.execute(
                "SELECT * FROM agents WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM agents
                WHERE user_id = ? AND app_id = ?
                ORDER BY created_at DESC
                """,
                (user_id, app_id),
            ).fetchall()
    return [_agent_from_row(row) for row in rows]


def count_agents(user_id: str) -> int:
    with _connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM agents WHERE user_id = ?",
            (user_id,),
        ).fetchone()
    return int(row["n"])


def get_agent(agent_id: str) -> Agent:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM agents WHERE id = ?", (agent_id,)).fetchone()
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


def list_tasks(agent_id: str | None = None, user_id: str | None = None) -> list[Task]:
    with _connect() as conn:
        if agent_id is not None:
            rows = conn.execute(
                "SELECT * FROM tasks WHERE agent_id = ? ORDER BY created_at DESC",
                (agent_id,),
            ).fetchall()
        elif user_id is not None:
            rows = conn.execute(
                """
                SELECT tasks.* FROM tasks
                JOIN agents ON agents.id = tasks.agent_id
                WHERE agents.user_id = ?
                ORDER BY tasks.created_at DESC
                """,
                (user_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM tasks ORDER BY created_at DESC"
            ).fetchall()
    return [_task_from_row(row) for row in rows]


def get_task(task_id: str) -> Task:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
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


def create_app(user_id: str, prompt: str, model_id: str) -> App:
    get_user(user_id)
    cleaned = prompt.strip()
    if not cleaned:
        raise ValueError("Describe the app you want to build.")
    app = App(
        id=_new_id(),
        user_id=user_id,
        prompt=cleaned,
        title=None,
        model_id=model_id.strip(),
        status="pending",
        spec=None,
        preview_html=None,
        error=None,
        created_at=_now(),
        completed_at=None,
    )
    if not app.model_id:
        raise ValueError("Model id is required.")
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO apps (
                id, user_id, prompt, title, model_id, status, spec,
                preview_html, error, created_at, completed_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                app.id,
                app.user_id,
                app.prompt,
                app.title,
                app.model_id,
                app.status,
                app.spec,
                app.preview_html,
                app.error,
                app.created_at,
                app.completed_at,
            ),
        )
    return app


def list_apps(user_id: str) -> list[App]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM apps WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
    return [_app_from_row(row) for row in rows]


def count_apps_this_month(user_id: str) -> int:
    start = _month_start()
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS n FROM apps
            WHERE user_id = ? AND created_at >= ?
            """,
            (user_id, start),
        ).fetchone()
    return int(row["n"])


def get_app(app_id: str) -> App:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM apps WHERE id = ?", (app_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"App {app_id!r} not found.")
    return _app_from_row(row)


def set_app_status(
    app_id: str,
    status: AppStatus,
    *,
    title: str | None = None,
    spec: str | None = None,
    preview_html: str | None = None,
    error: str | None = None,
) -> App:
    current = get_app(app_id)
    completed_at = _now() if status in {"completed", "failed"} else None
    next_spec = spec if spec is not None else current.spec
    next_preview = preview_html if preview_html is not None else current.preview_html
    next_error = error if status == "failed" else None
    with _connect() as conn:
        conn.execute(
            """
            UPDATE apps
            SET status = ?, title = COALESCE(?, title), spec = ?,
                preview_html = ?, error = ?, completed_at = ?
            WHERE id = ?
            """,
            (status, title, next_spec, next_preview, next_error, completed_at, app_id),
        )
    return get_app(app_id)


def _lock_from_row(row: sqlite3.Row) -> FileLock:
    return FileLock(
        app_id=row["app_id"],
        path=row["path"],
        holder_id=row["holder_id"],
        claimed_at=row["claimed_at"],
    )


def _file_from_row(row: sqlite3.Row) -> AppFile:
    return AppFile(
        app_id=row["app_id"],
        path=row["path"],
        content=row["content"],
        updated_by=row["updated_by"],
        updated_at=row["updated_at"],
    )


def claim_file_lock(app_id: str, path: str, holder_id: str) -> FileLock:
    get_app(app_id)
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM file_locks WHERE app_id = ? AND path = ?",
            (app_id, path),
        ).fetchone()
        if row is not None:
            if row["holder_id"] == holder_id:
                return _lock_from_row(row)
            raise LockBusyError(path, row["holder_id"])
        now = _now()
        conn.execute(
            """
            INSERT INTO file_locks (app_id, path, holder_id, claimed_at)
            VALUES (?, ?, ?, ?)
            """,
            (app_id, path, holder_id, now),
        )
    return FileLock(app_id=app_id, path=path, holder_id=holder_id, claimed_at=now)


def release_file_lock(app_id: str, path: str, holder_id: str) -> bool:
    with _connect() as conn:
        cur = conn.execute(
            """
            DELETE FROM file_locks
            WHERE app_id = ? AND path = ? AND holder_id = ?
            """,
            (app_id, path, holder_id),
        )
        return cur.rowcount > 0


def reassign_file_lock(app_id: str, path: str, new_holder_id: str) -> FileLock:
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM file_locks WHERE app_id = ? AND path = ?",
            (app_id, path),
        ).fetchone()
        now = _now()
        if row is None:
            conn.execute(
                """
                INSERT INTO file_locks (app_id, path, holder_id, claimed_at)
                VALUES (?, ?, ?, ?)
                """,
                (app_id, path, new_holder_id, now),
            )
        else:
            conn.execute(
                """
                UPDATE file_locks
                SET holder_id = ?, claimed_at = ?
                WHERE app_id = ? AND path = ?
                """,
                (new_holder_id, now, app_id, path),
            )
    return FileLock(
        app_id=app_id, path=path, holder_id=new_holder_id, claimed_at=now
    )


def get_file_lock(app_id: str, path: str) -> FileLock | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM file_locks WHERE app_id = ? AND path = ?",
            (app_id, path),
        ).fetchone()
    return _lock_from_row(row) if row else None


def put_file(app_id: str, path: str, content: str, updated_by: str | None) -> AppFile:
    get_app(app_id)
    now = _now()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO app_files (app_id, path, content, updated_by, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(app_id, path) DO UPDATE SET
                content = excluded.content,
                updated_by = excluded.updated_by,
                updated_at = excluded.updated_at
            """,
            (app_id, path, content, updated_by, now),
        )
    return AppFile(
        app_id=app_id,
        path=path,
        content=content,
        updated_by=updated_by,
        updated_at=now,
    )


def get_file(app_id: str, path: str) -> AppFile:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM app_files WHERE app_id = ? AND path = ?",
            (app_id, path),
        ).fetchone()
    if row is None:
        raise NotFoundError(f"File {path!r} not found.")
    return _file_from_row(row)


def list_files(app_id: str) -> list[AppFile]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM app_files WHERE app_id = ? ORDER BY path",
            (app_id,),
        ).fetchall()
    return [_file_from_row(row) for row in rows]


def list_file_locks(app_id: str) -> list[FileLock]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM file_locks WHERE app_id = ? ORDER BY path",
            (app_id,),
        ).fetchall()
    return [_lock_from_row(row) for row in rows]


def list_file_locks_for_user(user_id: str) -> list[FileLock]:
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT file_locks.* FROM file_locks
            JOIN apps ON apps.id = file_locks.app_id
            WHERE apps.user_id = ?
            ORDER BY file_locks.path
            """,
            (user_id,),
        ).fetchall()
    return [_lock_from_row(row) for row in rows]


def release_all_file_locks(app_id: str) -> int:
    with _connect() as conn:
        cur = conn.execute("DELETE FROM file_locks WHERE app_id = ?", (app_id,))
        return cur.rowcount


def snapshot_version(app_id: str, label: str) -> AppVersion:
    app = get_app(app_id)
    files = {item.path: item.content for item in list_files(app_id)}
    version = AppVersion(
        id=_new_id(),
        app_id=app_id,
        label=label,
        spec=app.spec,
        preview_html=app.preview_html,
        files_json=json.dumps(files),
        created_at=_now(),
    )
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO app_versions (
                id, app_id, label, spec, preview_html, files_json, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                version.id,
                version.app_id,
                version.label,
                version.spec,
                version.preview_html,
                version.files_json,
                version.created_at,
            ),
        )
    return version


def list_versions(app_id: str) -> list[AppVersion]:
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM app_versions
            WHERE app_id = ?
            ORDER BY created_at DESC
            """,
            (app_id,),
        ).fetchall()
    return [
        AppVersion(
            id=row["id"],
            app_id=row["app_id"],
            label=row["label"],
            spec=row["spec"],
            preview_html=row["preview_html"],
            files_json=row["files_json"],
            created_at=row["created_at"],
        )
        for row in rows
    ]


def restore_version(app_id: str, version_id: str) -> App:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM app_versions WHERE id = ? AND app_id = ?",
            (version_id, app_id),
        ).fetchone()
    if row is None:
        raise NotFoundError(f"Version {version_id!r} not found.")
    files = json.loads(row["files_json"] or "{}")
    with _connect() as conn:
        conn.execute("DELETE FROM app_files WHERE app_id = ?", (app_id,))
    for path, content in files.items():
        put_file(app_id, path, content, updated_by="rewind")
    return set_app_status(
        app_id,
        "completed",
        title=get_app(app_id).title,
        spec=row["spec"],
        preview_html=row["preview_html"],
    )


def enable_share(app_id: str) -> App:
    token = uuid.uuid4().hex
    with _connect() as conn:
        conn.execute(
            "UPDATE apps SET share_token = ? WHERE id = ?",
            (token, app_id),
        )
    return get_app(app_id)


def get_app_by_share(token: str) -> App:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM apps WHERE share_token = ?",
            (token,),
        ).fetchone()
    if row is None:
        raise NotFoundError("Share link is invalid.")
    return _app_from_row(row)


def set_brand(app_id: str, brand_json: str) -> App:
    get_app(app_id)
    with _connect() as conn:
        conn.execute(
            "UPDATE apps SET brand_json = ? WHERE id = ?",
            (brand_json, app_id),
        )
    return get_app(app_id)
