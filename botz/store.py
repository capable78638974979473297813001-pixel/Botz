"""SQLite persistence for users and many conversations per account."""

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
    user_id TEXT NOT NULL,
    model_id TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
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

CREATE INDEX IF NOT EXISTS idx_conversations_user_updated
    ON conversations(user_id, updated_at);
CREATE INDEX IF NOT EXISTS idx_messages_conversation
    ON messages(conversation_id, created_at);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _month_start() -> str:
    now = datetime.now(timezone.utc)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat(
        timespec="seconds"
    )


def _title_from(text: str) -> str:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return ""
    if len(cleaned) <= 42:
        return cleaned
    return cleaned[:41].rstrip(" ,.;:") + "…"


def _column_names(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _user_id_is_unique(conn: sqlite3.Connection) -> bool:
    for idx in conn.execute("PRAGMA index_list(conversations)").fetchall():
        if not idx["unique"]:
            continue
        cols = [
            info["name"]
            for info in conn.execute(f"PRAGMA index_info({idx['name']})").fetchall()
        ]
        if cols == ["user_id"]:
            return True
    return False


def _rebuild_conversations(conn: sqlite3.Connection) -> None:
    cols = _column_names(conn, "conversations")
    title_sql = "title" if "title" in cols else "''"
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.executescript(
        f"""
        CREATE TABLE conversations_new (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            model_id TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        INSERT INTO conversations_new (id, user_id, model_id, title, created_at, updated_at)
        SELECT id, user_id, model_id, {title_sql}, created_at, updated_at
        FROM conversations;
        DROP TABLE conversations;
        ALTER TABLE conversations_new RENAME TO conversations;
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_conversations_user_updated
            ON conversations(user_id, updated_at)
        """
    )
    conn.execute("PRAGMA foreign_keys = ON")


def _backfill_titles(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        """
        SELECT m.conversation_id, m.content
        FROM messages m
        INNER JOIN conversations c ON c.id = m.conversation_id
        WHERE c.title = ''
          AND m.role = 'user'
          AND m.created_at = (
            SELECT MIN(m2.created_at)
            FROM messages m2
            WHERE m2.conversation_id = m.conversation_id
              AND m2.role = 'user'
          )
        """
    ).fetchall()
    for row in rows:
        conn.execute(
            "UPDATE conversations SET title = ? WHERE id = ? AND title = ''",
            (_title_from(row["content"]), row["conversation_id"]),
        )


def _prepare(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA)
    if "conversations" not in {
        row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }:
        return
    cols = _column_names(conn, "conversations")
    if _user_id_is_unique(conn) or "title" not in cols:
        if _user_id_is_unique(conn):
            _rebuild_conversations(conn)
        elif "title" not in cols:
            conn.execute(
                "ALTER TABLE conversations ADD COLUMN title TEXT NOT NULL DEFAULT ''"
            )
    _backfill_titles(conn)


def _connect(path: str | Path | None = None) -> sqlite3.Connection:
    db = Path(path or db_path())
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    _prepare(conn)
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
    title = ""
    try:
        title = row["title"] or ""
    except (IndexError, KeyError):
        title = ""
    return Conversation(
        id=row["id"],
        user_id=row["user_id"],
        model_id=row["model_id"],
        title=title,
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


def _empty_conversation_row(conn: sqlite3.Connection, user_id: str) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT conversations.*
        FROM conversations
        WHERE conversations.user_id = ?
          AND NOT EXISTS (
            SELECT 1 FROM messages WHERE messages.conversation_id = conversations.id
          )
        ORDER BY conversations.updated_at DESC, conversations.id DESC
        LIMIT 1
        """,
        (user_id,),
    ).fetchone()


def create_conversation(user_id: str, model_id: str | None = None) -> Conversation:
    get_user(user_id)
    chosen = (model_id or "").strip() or DEFAULT_MODEL
    with _connect() as conn:
        empty = _empty_conversation_row(conn, user_id)
        if empty is not None:
            if chosen and empty["model_id"] != chosen:
                conn.execute(
                    """
                    UPDATE conversations
                    SET model_id = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (chosen, _now(), empty["id"]),
                )
                empty = conn.execute(
                    "SELECT * FROM conversations WHERE id = ?",
                    (empty["id"],),
                ).fetchone()
            return _convo_from_row(empty)
        now = _now()
        convo = Conversation(
            id=_new_id(),
            user_id=user_id,
            model_id=chosen,
            title="",
            created_at=now,
            updated_at=now,
        )
        conn.execute(
            """
            INSERT INTO conversations (id, user_id, model_id, title, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                convo.id,
                convo.user_id,
                convo.model_id,
                convo.title,
                convo.created_at,
                convo.updated_at,
            ),
        )
    return convo


def get_or_create_conversation(
    user_id: str, model_id: str | None = None
) -> Conversation:
    get_user(user_id)
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM conversations
            WHERE user_id = ?
            ORDER BY updated_at DESC, rowid DESC
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
    if row is not None:
        return _convo_from_row(row)
    return create_conversation(user_id, model_id)


def list_conversations(user_id: str) -> list[Conversation]:
    get_user(user_id)
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM conversations
            WHERE user_id = ?
            ORDER BY updated_at DESC, rowid DESC
            """,
            (user_id,),
        ).fetchall()
    return [_convo_from_row(row) for row in rows]


def get_conversation(conversation_id: str) -> Conversation:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
    if row is None:
        raise NotFoundError(f"Conversation {conversation_id!r} not found.")
    return _convo_from_row(row)


def get_conversation_for_user(conversation_id: str, user_id: str) -> Conversation:
    convo = get_conversation(conversation_id)
    if convo.user_id != user_id:
        raise NotFoundError(f"Conversation {conversation_id!r} not found.")
    return convo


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
        if role == "user":
            current = conn.execute(
                "SELECT title FROM conversations WHERE id = ?",
                (conversation_id,),
            ).fetchone()
            if current is not None and not (current["title"] or "").strip():
                conn.execute(
                    """
                    UPDATE conversations
                    SET title = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (_title_from(cleaned), msg.created_at, conversation_id),
                )
            else:
                conn.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (msg.created_at, conversation_id),
                )
        else:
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
            ORDER BY created_at ASC, rowid ASC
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
