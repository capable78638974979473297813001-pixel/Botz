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


def test_one_conversation_per_user():
    user = _user()
    first = store.get_or_create_conversation(user.id)
    second = store.get_or_create_conversation(user.id)
    assert first.id == second.id
    assert first.model_id == DEFAULT_MODEL


def test_messages_roundtrip():
    user = _user()
    convo = store.get_or_create_conversation(user.id)
    store.add_message(convo.id, "user", "Hello.")
    store.add_message(convo.id, "assistant", "Hi.")
    messages = store.list_messages(convo.id)
    assert [item.role for item in messages] == ["user", "assistant"]
    assert messages[0].content == "Hello."
    assert store.count_user_messages_this_month(user.id) == 1


def test_unknown_conversation():
    with pytest.raises(NotFoundError):
        store.get_conversation("missing")
    with pytest.raises(NotFoundError):
        store.add_message("missing", "user", "Nope")
