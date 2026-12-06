"""SQLite persistence for the account, threads, billing ledger, and notices."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from botz.config import DEFAULT_MODEL, db_path
from botz.domain import (
    ContactNote,
    Conversation,
    CustomModel,
    DuplicateUserError,
    Invoice,
    Message,
    MessageRole,
    MessageVia,
    Notice,
    NotFoundError,
    PlanId,
    Settings,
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
    archived_at TEXT,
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

CREATE TABLE IF NOT EXISTS settings (
    user_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL DEFAULT '',
    default_model TEXT NOT NULL DEFAULT '',
    voice_input INTEGER NOT NULL DEFAULT 1,
    speak_replies INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS invoices (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    plan TEXT NOT NULL,
    amount_usd INTEGER NOT NULL,
    period TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS notices (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    read_at TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS custom_models (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    model_id TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS reset_tokens (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    token TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    used_at TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS contacts (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_conversations_user_updated
    ON conversations(user_id, updated_at);
CREATE INDEX IF NOT EXISTS idx_messages_conversation
    ON messages(conversation_id, created_at);
CREATE INDEX IF NOT EXISTS idx_invoices_user
    ON invoices(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_notices_user
    ON notices(user_id, created_at);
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


def month_period(iso: str | None = None) -> str:
    if iso:
        return iso[:7]
    return datetime.now(timezone.utc).strftime("%Y-%m")


def _title_from(text: str) -> str:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return ""
    if len(cleaned) <= 42:
        return cleaned
    return cleaned[:41].rstrip(" ,.;:") + "…"


def _column_names(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }


def _row_get(row: sqlite3.Row, key: str, default=None):
    try:
        value = row[key]
    except (IndexError, KeyError):
        return default
    return default if value is None else value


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
    archived_sql = "archived_at" if "archived_at" in cols else "NULL"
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
            archived_at TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        INSERT INTO conversations_new
            (id, user_id, model_id, title, created_at, updated_at, archived_at)
        SELECT id, user_id, model_id, {title_sql}, created_at, updated_at, {archived_sql}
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


def _ensure_column(conn: sqlite3.Connection, table: str, name: str, ddl: str) -> None:
    if name not in _column_names(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {ddl}")


def _prepare(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA)
    names = _tables(conn)
    if "conversations" in names:
        cols = _column_names(conn, "conversations")
        if _user_id_is_unique(conn) or "title" not in cols:
            if _user_id_is_unique(conn):
                _rebuild_conversations(conn)
            elif "title" not in cols:
                conn.execute(
                    "ALTER TABLE conversations ADD COLUMN title TEXT NOT NULL DEFAULT ''"
                )
        _ensure_column(conn, "conversations", "archived_at", "archived_at TEXT")
        _backfill_titles(conn)
    if "users" in names:
        _ensure_column(
            conn, "users", "display_name", "display_name TEXT NOT NULL DEFAULT ''"
        )
        _ensure_column(
            conn, "users", "default_model", "default_model TEXT NOT NULL DEFAULT ''"
        )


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
        display_name=str(_row_get(row, "display_name", "") or ""),
        default_model=str(_row_get(row, "default_model", "") or ""),
    )


def _settings_from_row(row: sqlite3.Row) -> Settings:
    return Settings(
        user_id=row["user_id"],
        display_name=row["display_name"] or "",
        default_model=row["default_model"] or "",
        voice_input=bool(row["voice_input"]),
        speak_replies=bool(row["speak_replies"]),
    )


def _convo_from_row(row: sqlite3.Row) -> Conversation:
    return Conversation(
        id=row["id"],
        user_id=row["user_id"],
        model_id=row["model_id"],
        title=str(_row_get(row, "title", "") or ""),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        archived_at=_row_get(row, "archived_at"),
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


def _invoice_from_row(row: sqlite3.Row) -> Invoice:
    return Invoice(
        id=row["id"],
        user_id=row["user_id"],
        plan=row["plan"],  # type: ignore[arg-type]
        amount_usd=int(row["amount_usd"]),
        period=row["period"],
        note=row["note"] or "",
        created_at=row["created_at"],
    )


def _notice_from_row(row: sqlite3.Row) -> Notice:
    return Notice(
        id=row["id"],
        user_id=row["user_id"],
        title=row["title"],
        body=row["body"],
        created_at=row["created_at"],
        read_at=row["read_at"],
    )


def _custom_from_row(row: sqlite3.Row) -> CustomModel:
    return CustomModel(
        id=row["id"],
        user_id=row["user_id"],
        model_id=row["model_id"],
        label=row["label"] or "",
        created_at=row["created_at"],
    )


def _ensure_settings(conn: sqlite3.Connection, user_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM settings WHERE user_id = ?", (user_id,)
    ).fetchone()
    if row is not None:
        return row
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    display = ""
    default = ""
    if user is not None:
        display = str(_row_get(user, "display_name", "") or "")
        default = str(_row_get(user, "default_model", "") or "")
    conn.execute(
        """
        INSERT INTO settings (user_id, display_name, default_model, voice_input, speak_replies)
        VALUES (?, ?, ?, 1, 0)
        """,
        (user_id, display, default),
    )
    return conn.execute(
        "SELECT * FROM settings WHERE user_id = ?", (user_id,)
    ).fetchone()


def create_user(email: str, password_hash: str, plan: PlanId) -> User:
    from botz.plans import get_plan

    user = User(
        id=_new_id(),
        email=email,
        password_hash=password_hash,
        plan=plan,
        created_at=_now(),
    )
    chosen = get_plan(plan)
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
        _ensure_settings(conn, user.id)
        _insert_invoice(
            conn,
            user.id,
            chosen.id,
            chosen.price_usd,
            month_period(user.created_at),
            "Account opened.",
        )
        _insert_notice(
            conn,
            user.id,
            "Account",
            f"{chosen.name} recorded at ${chosen.price_usd}/mo.",
        )
    return get_user(user.id)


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
        _ensure_settings(conn, user.id)
    return get_user(user.id)


def get_user_by_email(email: str) -> User:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if row is None:
        raise NotFoundError(f"No account for {email!r}.")
    return _user_from_row(row)


def set_user_plan(user_id: str, plan: PlanId) -> User:
    from botz.plans import get_plan

    current = get_user(user_id)
    chosen = get_plan(plan)
    with _connect() as conn:
        conn.execute("UPDATE users SET plan = ? WHERE id = ?", (plan, user_id))
        if current.plan != plan:
            _insert_invoice(
                conn,
                user_id,
                chosen.id,
                chosen.price_usd,
                month_period(),
                f"Plan changed from {current.plan} to {chosen.id}.",
            )
            _insert_notice(
                conn,
                user_id,
                "Plan",
                f"{chosen.name} is now on this account (${chosen.price_usd}/mo).",
            )
    return get_user(user_id)


def set_user_email(user_id: str, email: str) -> User:
    get_user(user_id)
    with _connect() as conn:
        try:
            conn.execute("UPDATE users SET email = ? WHERE id = ?", (email, user_id))
        except sqlite3.IntegrityError as exc:
            raise DuplicateUserError(f"An account for {email!r} already exists.") from exc
    return get_user(user_id)


def set_user_password(user_id: str, password_hash: str) -> User:
    get_user(user_id)
    with _connect() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (password_hash, user_id),
        )
    return get_user(user_id)


def set_display_name(user_id: str, name: str) -> Settings:
    cleaned = " ".join((name or "").split())[:80]
    get_user(user_id)
    with _connect() as conn:
        _ensure_settings(conn, user_id)
        conn.execute(
            "UPDATE settings SET display_name = ? WHERE user_id = ?",
            (cleaned, user_id),
        )
        if "display_name" in _column_names(conn, "users"):
            conn.execute(
                "UPDATE users SET display_name = ? WHERE id = ?",
                (cleaned, user_id),
            )
    return get_settings(user_id)


def get_settings(user_id: str) -> Settings:
    get_user(user_id)
    with _connect() as conn:
        row = _ensure_settings(conn, user_id)
    return _settings_from_row(row)


def update_settings(
    user_id: str,
    *,
    display_name: str | None = None,
    default_model: str | None = None,
    voice_input: bool | None = None,
    speak_replies: bool | None = None,
) -> Settings:
    current = get_settings(user_id)
    name = current.display_name if display_name is None else " ".join(display_name.split())[:80]
    model = current.default_model if default_model is None else default_model.strip()
    voice = current.voice_input if voice_input is None else bool(voice_input)
    speak = current.speak_replies if speak_replies is None else bool(speak_replies)
    with _connect() as conn:
        _ensure_settings(conn, user_id)
        conn.execute(
            """
            UPDATE settings
            SET display_name = ?, default_model = ?, voice_input = ?, speak_replies = ?
            WHERE user_id = ?
            """,
            (name, model, 1 if voice else 0, 1 if speak else 0, user_id),
        )
        if "default_model" in _column_names(conn, "users"):
            conn.execute(
                "UPDATE users SET default_model = ?, display_name = ? WHERE id = ?",
                (model, name, user_id),
            )
    return get_settings(user_id)


def delete_user(user_id: str) -> None:
    get_user(user_id)
    with _connect() as conn:
        ids = [
            row["id"]
            for row in conn.execute(
                "SELECT id FROM conversations WHERE user_id = ?", (user_id,)
            )
        ]
        for convo_id in ids:
            conn.execute("DELETE FROM messages WHERE conversation_id = ?", (convo_id,))
        conn.execute("DELETE FROM conversations WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM settings WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM invoices WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM notices WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM custom_models WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM reset_tokens WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))


def _empty_conversation_row(
    conn: sqlite3.Connection, user_id: str
) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT conversations.*
        FROM conversations
        WHERE conversations.user_id = ?
          AND conversations.archived_at IS NULL
          AND NOT EXISTS (
            SELECT 1 FROM messages WHERE messages.conversation_id = conversations.id
          )
        ORDER BY conversations.updated_at DESC, conversations.id DESC
        LIMIT 1
        """,
        (user_id,),
    ).fetchone()


def _preferred_model(user_id: str, model_id: str | None) -> str:
    chosen = (model_id or "").strip()
    if chosen:
        return chosen
    try:
        settings = get_settings(user_id)
    except NotFoundError:
        return DEFAULT_MODEL
    return (settings.default_model or "").strip() or DEFAULT_MODEL


def create_conversation(user_id: str, model_id: str | None = None) -> Conversation:
    get_user(user_id)
    chosen = _preferred_model(user_id, model_id)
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
            INSERT INTO conversations
                (id, user_id, model_id, title, created_at, updated_at, archived_at)
            VALUES (?, ?, ?, ?, ?, ?, NULL)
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
            WHERE user_id = ? AND archived_at IS NULL
            ORDER BY updated_at DESC, rowid DESC
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
    if row is not None:
        return _convo_from_row(row)
    return create_conversation(user_id, model_id)


def list_conversations(
    user_id: str, *, archived: bool | None = False
) -> list[Conversation]:
    get_user(user_id)
    sql = """
        SELECT * FROM conversations
        WHERE user_id = ?
    """
    if archived is True:
        sql += " AND archived_at IS NOT NULL"
    elif archived is False:
        sql += " AND archived_at IS NULL"
    sql += " ORDER BY updated_at DESC, rowid DESC"
    with _connect() as conn:
        rows = conn.execute(sql, (user_id,)).fetchall()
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


def set_conversation_title(conversation_id: str, title: str) -> Conversation:
    get_conversation(conversation_id)
    cleaned = " ".join((title or "").split())[:80]
    with _connect() as conn:
        conn.execute(
            """
            UPDATE conversations
            SET title = ?, updated_at = ?
            WHERE id = ?
            """,
            (cleaned, _now(), conversation_id),
        )
    return get_conversation(conversation_id)


def archive_conversation(conversation_id: str, *, archived: bool = True) -> Conversation:
    get_conversation(conversation_id)
    stamp = _now() if archived else None
    with _connect() as conn:
        conn.execute(
            """
            UPDATE conversations
            SET archived_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (stamp, _now(), conversation_id),
        )
    return get_conversation(conversation_id)


def delete_conversation(conversation_id: str, user_id: str) -> None:
    get_conversation_for_user(conversation_id, user_id)
    with _connect() as conn:
        conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
        conn.execute(
            "DELETE FROM conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user_id),
        )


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


def count_messages(conversation_id: str) -> int:
    with _connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM messages WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()
    return int(row["n"])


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


def count_user_messages(user_id: str) -> int:
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS n
            FROM messages
            JOIN conversations ON conversations.id = messages.conversation_id
            WHERE conversations.user_id = ?
              AND messages.role = 'user'
            """,
            (user_id,),
        ).fetchone()
    return int(row["n"])


def usage_by_conversation(user_id: str) -> list[dict]:
    start = _month_start()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT conversations.id AS id,
                   conversations.title AS title,
                   conversations.model_id AS model_id,
                   conversations.updated_at AS updated_at,
                   conversations.archived_at AS archived_at,
                   SUM(CASE WHEN messages.role = 'user'
                             AND messages.created_at >= ? THEN 1 ELSE 0 END) AS month_n,
                   SUM(CASE WHEN messages.role = 'user' THEN 1 ELSE 0 END) AS all_n
            FROM conversations
            LEFT JOIN messages ON messages.conversation_id = conversations.id
            WHERE conversations.user_id = ?
            GROUP BY conversations.id
            ORDER BY month_n DESC, conversations.updated_at DESC
            """,
            (start, user_id),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "title": row["title"] or "",
            "model_id": row["model_id"],
            "updated_at": row["updated_at"],
            "archived": bool(row["archived_at"]),
            "month": int(row["month_n"] or 0),
            "all": int(row["all_n"] or 0),
        }
        for row in rows
    ]


def usage_by_model(user_id: str) -> list[dict]:
    start = _month_start()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT conversations.model_id AS model_id,
                   SUM(CASE WHEN messages.role = 'user'
                             AND messages.created_at >= ? THEN 1 ELSE 0 END) AS month_n,
                   SUM(CASE WHEN messages.role = 'user' THEN 1 ELSE 0 END) AS all_n
            FROM conversations
            LEFT JOIN messages ON messages.conversation_id = conversations.id
            WHERE conversations.user_id = ?
            GROUP BY conversations.model_id
            ORDER BY month_n DESC, model_id ASC
            """,
            (start, user_id),
        ).fetchall()
    return [
        {
            "model_id": row["model_id"],
            "month": int(row["month_n"] or 0),
            "all": int(row["all_n"] or 0),
        }
        for row in rows
    ]


def usage_by_via(user_id: str) -> dict[str, int]:
    start = _month_start()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT messages.via AS via, COUNT(*) AS n
            FROM messages
            JOIN conversations ON conversations.id = messages.conversation_id
            WHERE conversations.user_id = ?
              AND messages.role = 'user'
              AND messages.created_at >= ?
            GROUP BY messages.via
            """,
            (user_id, start),
        ).fetchall()
    counts = {"type": 0, "voice": 0}
    for row in rows:
        key = row["via"] if row["via"] in counts else "type"
        counts[key] += int(row["n"])
    return counts


def search_messages(user_id: str, query: str, *, limit: int = 80) -> list[dict]:
    cleaned = " ".join((query or "").split())
    if not cleaned:
        return []
    needle = f"%{cleaned}%"
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT messages.id AS id,
                   messages.content AS content,
                   messages.role AS role,
                   messages.created_at AS created_at,
                   conversations.id AS conversation_id,
                   conversations.title AS title
            FROM messages
            JOIN conversations ON conversations.id = messages.conversation_id
            WHERE conversations.user_id = ?
              AND messages.content LIKE ?
            ORDER BY messages.created_at DESC
            LIMIT ?
            """,
            (user_id, needle, limit),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "content": row["content"],
            "role": row["role"],
            "created_at": row["created_at"],
            "conversation_id": row["conversation_id"],
            "title": row["title"] or "",
        }
        for row in rows
    ]


def _insert_invoice(
    conn: sqlite3.Connection,
    user_id: str,
    plan: str,
    amount_usd: int,
    period: str,
    note: str,
) -> Invoice:
    item = Invoice(
        id=_new_id(),
        user_id=user_id,
        plan=plan,  # type: ignore[arg-type]
        amount_usd=amount_usd,
        period=period,
        note=note,
        created_at=_now(),
    )
    conn.execute(
        """
        INSERT INTO invoices (id, user_id, plan, amount_usd, period, note, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            item.id,
            item.user_id,
            item.plan,
            item.amount_usd,
            item.period,
            item.note,
            item.created_at,
        ),
    )
    return item


def list_invoices(user_id: str) -> list[Invoice]:
    get_user(user_id)
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM invoices
            WHERE user_id = ?
            ORDER BY created_at DESC, rowid DESC
            """,
            (user_id,),
        ).fetchall()
    return [_invoice_from_row(row) for row in rows]


def get_invoice_for_user(invoice_id: str, user_id: str) -> Invoice:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM invoices WHERE id = ? AND user_id = ?",
            (invoice_id, user_id),
        ).fetchone()
    if row is None:
        raise NotFoundError(f"Invoice {invoice_id!r} not found.")
    return _invoice_from_row(row)


def _insert_notice(
    conn: sqlite3.Connection, user_id: str, title: str, body: str
) -> Notice:
    item = Notice(
        id=_new_id(),
        user_id=user_id,
        title=title,
        body=body,
        created_at=_now(),
    )
    conn.execute(
        """
        INSERT INTO notices (id, user_id, title, body, created_at, read_at)
        VALUES (?, ?, ?, ?, ?, NULL)
        """,
        (item.id, item.user_id, item.title, item.body, item.created_at),
    )
    return item


def add_notice(user_id: str, title: str, body: str) -> Notice:
    get_user(user_id)
    with _connect() as conn:
        item = _insert_notice(conn, user_id, title, body)
    return item


def list_notices(user_id: str) -> list[Notice]:
    get_user(user_id)
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM notices
            WHERE user_id = ?
            ORDER BY created_at DESC, rowid DESC
            """,
            (user_id,),
        ).fetchall()
    return [_notice_from_row(row) for row in rows]


def unread_notice_count(user_id: str) -> int:
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS n FROM notices
            WHERE user_id = ? AND read_at IS NULL
            """,
            (user_id,),
        ).fetchone()
    return int(row["n"]) if row else 0


def get_notice_for_user(notice_id: str, user_id: str) -> Notice:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM notices WHERE id = ? AND user_id = ?",
            (notice_id, user_id),
        ).fetchone()
    if row is None:
        raise NotFoundError(f"Notice {notice_id!r} not found.")
    return _notice_from_row(row)


def mark_notice_read(notice_id: str, user_id: str) -> Notice:
    get_notice_for_user(notice_id, user_id)
    with _connect() as conn:
        conn.execute(
            """
            UPDATE notices SET read_at = ?
            WHERE id = ? AND user_id = ? AND read_at IS NULL
            """,
            (_now(), notice_id, user_id),
        )
    return get_notice_for_user(notice_id, user_id)


def maybe_usage_notice(user_id: str, used: int, cap: int | None) -> None:
    if cap is None or cap <= 0:
        return
    if used < int(cap * 0.8):
        return
    title = "Usage"
    with _connect() as conn:
        existing = conn.execute(
            """
            SELECT id FROM notices
            WHERE user_id = ? AND title = ? AND created_at >= ?
            LIMIT 1
            """,
            (user_id, title, _month_start()),
        ).fetchone()
        if existing is not None:
            return
        if used >= cap:
            body = f"{used} of {cap} messages used this month."
        else:
            body = f"{used} of {cap} messages used this month."
        _insert_notice(conn, user_id, title, body)


def list_custom_models(user_id: str) -> list[CustomModel]:
    get_user(user_id)
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM custom_models
            WHERE user_id = ?
            ORDER BY created_at DESC
            """,
            (user_id,),
        ).fetchall()
    return [_custom_from_row(row) for row in rows]


def add_custom_model(user_id: str, model_id: str, label: str = "") -> CustomModel:
    get_user(user_id)
    cleaned = (model_id or "").strip()
    if not cleaned or "/" not in cleaned:
        raise ValueError("Use an OpenRouter model id, like openai/gpt-4o-mini.")
    item = CustomModel(
        id=_new_id(),
        user_id=user_id,
        model_id=cleaned,
        label=" ".join((label or "").split())[:60],
        created_at=_now(),
    )
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO custom_models (id, user_id, model_id, label, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (item.id, item.user_id, item.model_id, item.label, item.created_at),
        )
    return item


def delete_custom_model(model_row_id: str, user_id: str) -> None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT id FROM custom_models WHERE id = ? AND user_id = ?",
            (model_row_id, user_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Model {model_row_id!r} not found.")
        conn.execute(
            "DELETE FROM custom_models WHERE id = ? AND user_id = ?",
            (model_row_id, user_id),
        )


def create_reset_token(email: str) -> str | None:
    try:
        user = get_user_by_email(email)
    except NotFoundError:
        return None
    token = uuid.uuid4().hex
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO reset_tokens (id, user_id, token, created_at, used_at)
            VALUES (?, ?, ?, ?, NULL)
            """,
            (_new_id(), user.id, token, _now()),
        )
    return token


def use_reset_token(token: str, password_hash: str) -> User:
    cleaned = (token or "").strip()
    if not cleaned:
        raise ValueError("Reset page is missing.")
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM reset_tokens WHERE token = ?",
            (cleaned,),
        ).fetchone()
        if row is None or row["used_at"]:
            raise NotFoundError("That reset page is not valid.")
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (password_hash, row["user_id"]),
        )
        conn.execute(
            "UPDATE reset_tokens SET used_at = ? WHERE id = ?",
            (_now(), row["id"]),
        )
        user_id = row["user_id"]
    return get_user(user_id)


def add_contact(email: str, body: str) -> ContactNote:
    cleaned_email = (email or "").strip().lower()
    cleaned_body = (body or "").strip()
    if not cleaned_email or "@" not in cleaned_email:
        raise ValueError("Enter a valid email address.")
    if len(cleaned_body) < 8:
        raise ValueError("Write a little more.")
    item = ContactNote(
        id=_new_id(),
        email=cleaned_email,
        body=cleaned_body[:4000],
        created_at=_now(),
    )
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO contacts (id, email, body, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (item.id, item.email, item.body, item.created_at),
        )
    return item


def list_contacts() -> list[ContactNote]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM contacts ORDER BY created_at DESC"
        ).fetchall()
    return [
        ContactNote(
            id=row["id"],
            email=row["email"],
            body=row["body"],
            created_at=row["created_at"],
        )
        for row in rows
    ]


def export_account(user_id: str) -> dict:
    user = get_user(user_id)
    settings = get_settings(user_id)
    threads = []
    for convo in list_conversations(user_id, archived=None):
        threads.append(
            {
                "id": convo.id,
                "title": convo.title,
                "model_id": convo.model_id,
                "created_at": convo.created_at,
                "updated_at": convo.updated_at,
                "archived_at": convo.archived_at,
                "messages": [
                    {
                        "id": msg.id,
                        "role": msg.role,
                        "content": msg.content,
                        "via": msg.via,
                        "created_at": msg.created_at,
                    }
                    for msg in list_messages(convo.id)
                ],
            }
        )
    payload = {
        "email": user.email,
        "plan": user.plan,
        "created_at": user.created_at,
        "settings": {
            "display_name": settings.display_name,
            "default_model": settings.default_model,
            "voice_input": settings.voice_input,
            "speak_replies": settings.speak_replies,
        },
        "conversations": threads,
        "invoices": [
            {
                "id": item.id,
                "plan": item.plan,
                "amount_usd": item.amount_usd,
                "period": item.period,
                "note": item.note,
                "created_at": item.created_at,
            }
            for item in list_invoices(user_id)
        ],
    }
    json.dumps(payload)
    return payload
