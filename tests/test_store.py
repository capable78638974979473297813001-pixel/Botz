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
