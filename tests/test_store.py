import pytest

from botz import store
from botz.config import DEFAULT_MODEL
from botz.domain import DuplicateAgentError, NotFoundError


def test_create_and_get_agent():
    agent = store.create_agent("Scout", "You research.", DEFAULT_MODEL)
    loaded = store.get_agent(agent.id)
    assert loaded.name == "Scout"
    assert loaded.instructions == "You research."
    assert loaded.model_id == DEFAULT_MODEL


def test_agent_name_must_be_unique():
    store.create_agent("Scout", "You research.", DEFAULT_MODEL)
    with pytest.raises(DuplicateAgentError):
        store.create_agent("Scout", "Duplicate.", DEFAULT_MODEL)


def test_create_task_assigned_to_agent():
    agent = store.create_agent("Maker", "You build things.", DEFAULT_MODEL)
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
    agent = store.create_agent("Writer", "You write.", DEFAULT_MODEL)
    task = store.create_task(agent.id, "Write a slogan.")
    updated = store.set_task_status(task.id, "completed", result="Ship it.")
    assert updated.status == "completed"
    assert updated.result == "Ship it."
    assert updated.completed_at is not None
