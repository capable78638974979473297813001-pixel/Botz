import pytest

from botz import store
from botz.auth import hash_password
from botz.config import DEFAULT_MODEL
from botz.domain import DuplicateAgentError, DuplicateUserError, NotFoundError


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


def test_create_and_get_agent():
    user = _user()
    agent = store.create_agent(
        user.id, "Scout", "You research.", DEFAULT_MODEL, role="planner"
    )
    loaded = store.get_agent(agent.id)
    assert loaded.name == "Scout"
    assert loaded.user_id == user.id
    assert loaded.role == "planner"


def test_agent_name_unique_per_user():
    user = _user()
    other = _user("other@example.com")
    store.create_agent(user.id, "Scout", "You research.", DEFAULT_MODEL)
    with pytest.raises(DuplicateAgentError):
        store.create_agent(user.id, "Scout", "Duplicate.", DEFAULT_MODEL)
    store.create_agent(other.id, "Scout", "Fine for another user.", DEFAULT_MODEL)


def test_create_task_assigned_to_agent():
    user = _user()
    agent = store.create_agent(user.id, "Maker", "You build things.", DEFAULT_MODEL)
    task = store.create_task(agent.id, "Design a landing page.")
    assert task.agent_id == agent.id
    assert task.status == "pending"
    assert store.get_task(task.id).prompt == "Design a landing page."
    assert [item.id for item in store.list_tasks(agent.id)] == [task.id]


def test_unknown_agent_and_task():
    with pytest.raises(NotFoundError):
        store.get_agent("missing")
    with pytest.raises(NotFoundError):
        store.create_task("missing", "Nope")
    with pytest.raises(NotFoundError):
        store.get_task("missing")


def test_set_task_result():
    user = _user()
    agent = store.create_agent(user.id, "Writer", "You write.", DEFAULT_MODEL)
    task = store.create_task(agent.id, "Write a slogan.")
    updated = store.set_task_status(task.id, "completed", result="Ship it.")
    assert updated.status == "completed"
    assert updated.result == "Ship it."
    assert updated.completed_at is not None


def test_create_app():
    user = _user()
    app = store.create_app(user.id, "A habit tracker.", DEFAULT_MODEL)
    assert app.status == "pending"
    assert store.list_apps(user.id)[0].id == app.id
    assert store.count_apps_this_month(user.id) == 1


def test_set_app_status_preserves_spec_and_preview():
    user = _user()
    app = store.create_app(user.id, "A habit tracker.", DEFAULT_MODEL)
    store.set_app_status(
        app.id,
        "completed",
        title="Habit Garden",
        spec='{"title":"Habit Garden","messages":[{"role":"user"}]}',
        preview_html="<html><body><h1>Habit Garden</h1></body></html>",
    )
    running = store.set_app_status(app.id, "running")
    assert running.status == "running"
    assert running.title == "Habit Garden"
    assert "Habit Garden" in (running.spec or "")
    assert "messages" in (running.spec or "")
    assert running.preview_html is not None
    assert "<h1>Habit Garden</h1>" in running.preview_html
    failed = store.set_app_status(app.id, "failed", error="Model call failed.")
    assert failed.status == "failed"
    assert failed.error == "Model call failed."
    assert "<h1>Habit Garden</h1>" in (failed.preview_html or "")


def test_migrates_legacy_agents_table():
    import sqlite3

    from botz.config import db_path

    path = db_path()
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        DROP TABLE IF EXISTS tasks;
        DROP TABLE IF EXISTS agents;
        DROP TABLE IF EXISTS app_files;
        DROP TABLE IF EXISTS file_locks;
        DROP TABLE IF EXISTS app_versions;
        DROP TABLE IF EXISTS apps;
        DROP TABLE IF EXISTS users;
        CREATE TABLE agents (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            instructions TEXT NOT NULL,
            model_id TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        INSERT INTO agents (id, name, instructions, model_id, created_at)
        VALUES (
            'legacy1',
            'Scout',
            'You research.',
            'openai/gpt-4o-mini',
            '2026-01-01T00:00:00+00:00'
        );
        """
    )
    conn.commit()
    conn.close()

    user = _user("legacy@example.com")
    scout = store.get_agent("legacy1")
    assert scout.name == "Scout"
    assert scout.role == "builder"
    assert scout.user_id == user.id
    store.create_agent(user.id, "Maya", "You plan.", DEFAULT_MODEL, role="planner")
    names = {agent.name for agent in store.list_agents(user.id)}
    assert names == {"Scout", "Maya"}


def test_file_locks_list_and_release_all():
    user = _user("locks-store@example.com")
    app = store.create_app(user.id, "A ledger.", DEFAULT_MODEL)
    agent = store.create_agent(
        user.id, "Bo", "You build.", DEFAULT_MODEL, role="builder", app_id=app.id
    )
    store.claim_file_lock(app.id, "index.html", agent.id)
    store.claim_file_lock(app.id, "app.js", agent.id)
    listed = store.list_file_locks(app.id)
    assert {lock.path for lock in listed} == {"index.html", "app.js"}
    assert store.list_file_locks_for_user(user.id)
    assert store.release_all_file_locks(app.id) == 2
    assert store.list_file_locks(app.id) == []
