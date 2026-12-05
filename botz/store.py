"""SQLite persistence for users and the one conversation per account."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from botz.config import DEFAULT_MODEL, db_path
from botz.domain import (
    Conversation,
    DuplicateUserError,
    Message,
    MessageRole,
    MessageVia,
    NotFoundError,
    PlanId,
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

CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL UNIQUE,
    model_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    via TEXT NOT NULL DEFAULT 'type',
    created_at TEXT NOT NULL,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id)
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
    conn.commit()
    return conn


def _user_from_row(row: sqlite3.Row) -> User:
    return User(
        id=row["id"],
        email=row["email"],
        password_hash=row["password_hash"],
        plan=row["plan"],  # type: ignore[arg-type]
        created_at=row["created_at"],
    )


def _convo_from_row(row: sqlite3.Row) -> Conversation:
    return Conversation(
        id=row["id"],
        user_id=row["user_id"],
        model_id=row["model_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _msg_from_row(row: sqlite3.Row) -> Message:
    return Message(
        id=row["id"],
        conversation_id=row["conversation_id"],
        role=row["role"],  # type: ignore[arg-type]
        content=row["content"],
        via=row["via"] if row["via"] in {"type", "voice"} else "type",  # type: ignore[arg-type]
        created_at=row["created_at"],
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


def get_or_create_conversation(
    user_id: str, model_id: str | None = None
) -> Conversation:
    get_user(user_id)
    chosen = (model_id or "").strip() or DEFAULT_MODEL
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM conversations WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if row is not None:
            return _convo_from_row(row)
        now = _now()
        convo = Conversation(
            id=_new_id(),
            user_id=user_id,
            model_id=chosen,
            created_at=now,
            updated_at=now,
        )
        conn.execute(
            """
            INSERT INTO conversations (id, user_id, model_id, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (convo.id, convo.user_id, convo.model_id, convo.created_at, convo.updated_at),
        )
    return convo


def get_conversation(conversation_id: str) -> Conversation:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
    if row is None:
        raise NotFoundError(f"Conversation {conversation_id!r} not found.")
    return _convo_from_row(row)


def set_conversation_model(conversation_id: str, model_id: str) -> Conversation:
    get_conversation(conversation_id)
    chosen = model_id.strip()
    if not chosen:
        raise ValueError("Model id is required.")
    with _connect() as conn:
        conn.execute(
            """
            UPDATE conversations
            SET model_id = ?, updated_at = ?
            WHERE id = ?
            """,
            (chosen, _now(), conversation_id),
        )
    return get_conversation(conversation_id)


def add_message(
    conversation_id: str,
    role: MessageRole,
    content: str,
    *,
    via: MessageVia = "type",
) -> Message:
    get_conversation(conversation_id)
    cleaned = content.strip()
    if not cleaned:
        raise ValueError("Message is empty.")
    if role not in {"user", "assistant"}:
        raise ValueError("Role must be user or assistant.")
    if via not in {"type", "voice"}:
        via = "type"
    msg = Message(
        id=_new_id(),
        conversation_id=conversation_id,
        role=role,
        content=cleaned,
        via=via,
        created_at=_now(),
    )
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO messages (id, conversation_id, role, content, via, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                msg.id,
                msg.conversation_id,
                msg.role,
                msg.content,
                msg.via,
                msg.created_at,
            ),
        )
        conn.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (msg.created_at, conversation_id),
        )
    return msg


def list_messages(conversation_id: str) -> list[Message]:
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM messages
            WHERE conversation_id = ?
            ORDER BY created_at ASC, id ASC
            """,
            (conversation_id,),
        ).fetchall()
    return [_msg_from_row(row) for row in rows]


def count_user_messages_this_month(user_id: str) -> int:
    start = _month_start()
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS n
            FROM messages
            JOIN conversations ON conversations.id = messages.conversation_id
            WHERE conversations.user_id = ?
              AND messages.role = 'user'
              AND messages.created_at >= ?
            """,
            (user_id, start),
        ).fetchone()
    return int(row["n"])
