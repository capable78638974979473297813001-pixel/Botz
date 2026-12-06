import sqlite3

import pytest

from botz import store
from botz.auth import hash_password
from botz.config import DEFAULT_MODEL
from botz.domain import DuplicateUserError, NotFoundError


def _user(email="dev@example.com", plan="starter"):
    return store.create_user(email, hash_password("password123"), plan)


def test_create_and_get_user():
    user = _user()
    loaded = store.get_user(user.id)
    assert loaded.email == "dev@example.com"
    assert loaded.plan == "starter"
    assert store.get_user_by_email("dev@example.com").id == user.id


def test_duplicate_email():
    _user()
    with pytest.raises(DuplicateUserError):
        _user()


def test_latest_conversation_reused_until_another_starts():
    user = _user()
    first = store.get_or_create_conversation(user.id)
    second = store.get_or_create_conversation(user.id)
    assert first.id == second.id
    assert first.model_id == DEFAULT_MODEL
    assert first.title == ""


def test_multiple_conversations_and_titles():
    user = _user()
    first = store.create_conversation(user.id)
    store.add_message(first.id, "user", "Hello from the first stool.")
    store.add_message(first.id, "assistant", "Hi.")
    second = store.create_conversation(user.id)
    assert second.id != first.id
    store.add_message(second.id, "user", "A later thread about soup.")
    listed = store.list_conversations(user.id)
    assert [item.id for item in listed] == [second.id, first.id]
    assert listed[0].title == "A later thread about soup."
    assert listed[1].title == "Hello from the first stool."
    assert store.list_messages(first.id)[0].content == "Hello from the first stool."
    assert store.count_user_messages_this_month(user.id) == 2


def test_empty_conversation_is_reused():
    user = _user()
    first = store.create_conversation(user.id)
    again = store.create_conversation(user.id)
    assert first.id == again.id
    store.add_message(first.id, "user", "Now it is used.")
    other = store.create_conversation(user.id)
    assert other.id != first.id


def test_conversation_belongs_to_owner():
    owner = _user("a@example.com")
    other = _user("b@example.com")
    convo = store.create_conversation(owner.id)
    loaded = store.get_conversation_for_user(convo.id, owner.id)
    assert loaded.id == convo.id
    with pytest.raises(NotFoundError):
        store.get_conversation_for_user(convo.id, other.id)


def test_messages_roundtrip():
    user = _user()
    convo = store.get_or_create_conversation(user.id)
    store.add_message(convo.id, "user", "Hello.")
    store.add_message(convo.id, "assistant", "Hi.")
    messages = store.list_messages(convo.id)
    assert [item.role for item in messages] == ["user", "assistant"]
    assert messages[0].content == "Hello."
    assert store.count_user_messages_this_month(user.id) == 1
    assert store.get_conversation(convo.id).title == "Hello."


def test_archive_settings_search_and_invoices():
    user = _user()
    convo = store.create_conversation(user.id)
    store.add_message(convo.id, "user", "A line to find later.")
    store.archive_conversation(convo.id, archived=True)
    assert store.list_conversations(user.id) == []
    held = store.list_conversations(user.id, archived=True)
    assert [item.id for item in held] == [convo.id]
    store.archive_conversation(convo.id, archived=False)
    assert store.list_conversations(user.id)[0].id == convo.id
    hits = store.search_messages(user.id, "find later")
    assert hits and hits[0]["content"] == "A line to find later."
    settings = store.update_settings(
        user.id, display_name="Ada", default_model="openai/gpt-4o", speak_replies=True
    )
    assert settings.display_name == "Ada"
    assert settings.speak_replies is True
    invoices = store.list_invoices(user.id)
    assert invoices and invoices[0].amount_usd == 15
    notices = store.list_notices(user.id)
    assert notices and notices[0].title == "Account"


def test_unknown_conversation():
    with pytest.raises(NotFoundError):
        store.get_conversation("missing")
    with pytest.raises(NotFoundError):
        store.add_message("missing", "user", "Nope")


def test_legacy_one_conversation_schema_migrates(tmp_path, monkeypatch):
    path = tmp_path / "legacy.db"
    monkeypatch.setenv("BOTZ_DB_PATH", str(path))
    raw = sqlite3.connect(path)
    raw.executescript(
        """
        CREATE TABLE users (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            plan TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE conversations (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL UNIQUE,
            model_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE messages (
            id TEXT PRIMARY KEY,
            conversation_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            via TEXT NOT NULL DEFAULT 'type',
            created_at TEXT NOT NULL
        );
        INSERT INTO users VALUES (
            'u1', 'old@example.com', 'hash', 'starter', '2026-01-01T00:00:00+00:00'
        );
        INSERT INTO conversations VALUES (
            'c1', 'u1', 'openai/gpt-4o-mini',
            '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00'
        );
        INSERT INTO messages VALUES (
            'm1', 'c1', 'user', 'Old thread from before.', 'type',
            '2026-01-01T00:00:00+00:00'
        );
        """
    )
    raw.commit()
    raw.close()

    old = store.get_conversation("c1")
    assert old.user_id == "u1"
    assert old.title == "Old thread from before."
    extra = store.create_conversation("u1")
    assert extra.id != "c1"
    store.add_message(extra.id, "user", "A second tab.")
    assert [item.id for item in store.list_conversations("u1")] == [extra.id, "c1"]
