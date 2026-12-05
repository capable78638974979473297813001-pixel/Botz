from botz.auth import hash_password
from botz.chat import start_thread, talk, thread_for
from botz import store
from tests.conftest import fake_llm, signup


def test_talk_persists_both_sides(stub_llm):
    user = store.create_user("chat@example.com", hash_password("password123"), "starter")
    result = talk(user, "Tell me a short hello.", invoke=fake_llm)
    assert result["user"].content == "Tell me a short hello."
    assert "Tell me a short hello." in result["reply"].content
    assert len(result["messages"]) == 2
    assert result["conversation"].title == "Tell me a short hello."


def test_talk_stays_on_named_thread(stub_llm):
    user = store.create_user("two@example.com", hash_password("password123"), "starter")
    first = talk(user, "First stool.", invoke=fake_llm)
    second = start_thread(user)
    later = talk(
        user,
        "Second stool.",
        conversation_id=second["conversation"].id,
        invoke=fake_llm,
    )
    assert later["conversation"].id == second["conversation"].id
    assert later["conversation"].id != first["conversation"].id
    resumed = thread_for(user, first["conversation"].id)
    assert [item.content for item in resumed["messages"] if item.role == "user"] == [
        "First stool."
    ]
    assert len(resumed["conversations"]) == 2


def test_chat_uses_stub_from_api(client, stub_llm):
    signup(client)
    sent = client.post("/api/chat", json={"content": "Keep this quiet."})
    assert sent.status_code == 200
    assert "Keep this quiet." in sent.json()["reply"]["content"]
