from botz.config import DEFAULT_MODEL
from tests.conftest import signup


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_plans_are_paid_only(client):
    response = client.get("/api/plans")
    body = response.json()
    ids = [plan["id"] for plan in body["plans"]]
    assert ids == ["starter", "pro", "enterprise"]
    assert "free" not in ids
    prices = {plan["id"]: plan["price_usd"] for plan in body["plans"]}
    assert prices == {"starter": 15, "pro": 45, "enterprise": 200}
    assert "paid-only" in body["payments"].lower()


def test_signup_requires_paid_plan(client):
    missing = client.post(
        "/api/auth/signup",
        json={"email": "a@example.com", "password": "password123"},
    )
    assert missing.status_code == 422
    free = client.post(
        "/api/auth/signup",
        json={"email": "a@example.com", "password": "password123", "plan": "free"},
    )
    assert free.status_code == 400
    assert "paid-only" in free.json()["detail"].lower()


def test_signup_signin_me(client):
    created = signup(client, plan="pro")
    assert created["email"] == "dev@example.com"
    assert created["plan"] == "pro"
    me = client.get("/api/me")
    assert me.status_code == 200
    assert me.json()["plan"] == "pro"
    client.post("/api/auth/signout")
    assert client.get("/api/me").status_code == 401
    signed = client.post(
        "/api/auth/signin",
        json={"email": "dev@example.com", "password": "password123"},
    )
    assert signed.status_code == 200
    assert signed.json()["plan"] == "pro"


def test_unauthenticated_api_is_401(client):
    assert client.get("/api/chat").status_code == 401
    assert client.get("/api/models").status_code == 401


def test_models_catalog_requires_auth(client):
    signup(client)
    response = client.get("/api/models")
    body = response.json()
    assert body["default"] == DEFAULT_MODEL
    ids = [model["id"] for model in body["models"]]
    assert DEFAULT_MODEL in ids
    assert body["can_choose_any_model"] is True
    assert "fable 5.2" in body["note"].lower()


def test_change_plan(client):
    signup(client, plan="starter")
    updated = client.post("/api/me/plan", json={"plan": "enterprise"})
    assert updated.status_code == 200
    assert updated.json()["plan"] == "enterprise"
    bad = client.post("/api/me/plan", json={"plan": "free"})
    assert bad.status_code == 400


def test_chat_roundtrip(client, stub_llm):
    signup(client, plan="starter")
    empty = client.get("/api/chat")
    assert empty.status_code == 200
    assert empty.json()["messages"] == []
    sent = client.post("/api/chat", json={"content": "What is 2 plus 2?"})
    assert sent.status_code == 200, sent.text
    body = sent.json()
    assert body["user"]["content"] == "What is 2 plus 2?"
    assert body["user"]["role"] == "user"
    assert body["reply"]["role"] == "assistant"
    assert "What is 2 plus 2?" in body["reply"]["content"]
    assert len(body["messages"]) == 2
    again = client.get("/api/chat")
    assert len(again.json()["messages"]) == 2
    assert body["conversation_id"] == again.json()["conversation_id"]
    assert again.json()["conversations"][0]["title"] == "What is 2 plus 2?"


def test_new_and_resume_conversations(client, stub_llm):
    signup(client)
    first = client.post("/api/chat", json={"content": "Talk about bread."})
    assert first.status_code == 200, first.text
    first_id = first.json()["conversation_id"]
    created = client.post("/api/chat/new", json={})
    assert created.status_code == 200, created.text
    second_id = created.json()["conversation_id"]
    assert second_id != first_id
    assert created.json()["messages"] == []
    second = client.post(
        "/api/chat",
        json={"content": "Talk about rain.", "conversation_id": second_id},
    )
    assert second.status_code == 200, second.text
    assert second.json()["conversation_id"] == second_id
    listed = client.get("/api/chat")
    ids = [item["id"] for item in listed.json()["conversations"]]
    assert ids == [second_id, first_id]
    opened = client.get(f"/api/chat/{first_id}")
    assert opened.status_code == 200
    assert [msg["content"] for msg in opened.json()["messages"] if msg["role"] == "user"] == [
        "Talk about bread."
    ]
    latest = client.get("/api/chat")
    assert latest.json()["conversation_id"] == second_id


def test_conversation_is_private(client, stub_llm):
    signup(client, email="owner@example.com")
    sent = client.post("/api/chat", json={"content": "Private stool."})
    convo_id = sent.json()["conversation_id"]
    client.post("/api/auth/signout")
    signup(client, email="other@example.com")
    missing = client.get(f"/api/chat/{convo_id}")
    assert missing.status_code == 404
    blocked = client.post(
        "/api/chat",
        json={"content": "Peek.", "conversation_id": convo_id},
    )
    assert blocked.status_code == 404


def test_voice_flag_is_stored(client, stub_llm):
    signup(client)
    sent = client.post(
        "/api/chat",
        json={"content": "Hello from the mic.", "via": "voice"},
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["user"]["via"] == "voice"
    assert sent.json()["reply"]["via"] == "voice"


def test_monthly_message_limit(client, stub_llm, monkeypatch):
    signup(client, plan="starter")
    monkeypatch.setattr("botz.store.count_user_messages_this_month", lambda user_id: 40)
    blocked = client.post("/api/chat", json={"content": "One more."})
    assert blocked.status_code == 403
    assert "40 messages" in blocked.json()["detail"]


def test_home_html_logged_out(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Create account" in response.text
    assert "Sign in" in response.text
    lowered = response.text.lower()
    for phrase in (
        "langgraph",
        "openrouter",
        "paid full-stack",
        "no free tier",
        "describe an app",
        "what should we make",
        "grok",
        "teammate",
        "lovable",
        "new bot",
        "new group",
    ):
        assert phrase not in lowered
    assert "Free" not in response.text


def test_pricing_html_has_no_free_tier(client):
    page = client.get("/pricing")
    assert page.status_code == 200
    assert "$15" in page.text
    assert "$45" in page.text
    assert "$200" in page.text
    assert "Free" not in page.text
    assert "Starter" in page.text


def test_html_signup_opens_the_bar(client, stub_llm):
    created = client.post(
        "/signup",
        data={
            "email": "ui@example.com",
            "password": "password123",
            "plan": "starter",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    home = client.get("/")
    assert home.status_code == 200
    assert 'id="talk"' in home.text
    assert 'id="said"' in home.text
    assert 'id="mic"' in home.text
    assert 'id="log"' in home.text
    assert 'id="tabs"' in home.text
    assert 'id="another"' in home.text
    assert 'name="conversation_id"' in home.text
    assert "/static/voice.js" in home.text
    assert "/static/chat.js" in home.text
    lowered = home.text.lower()
    for phrase in (
        "new bot",
        "new group",
        "studio-stage",
        "what should we make",
        "prompt dock",
        "lovable",
        "grok",
    ):
        assert phrase not in lowered
    talked = client.post(
        "/talk",
        data={"content": "Are you there?", "model_id": DEFAULT_MODEL},
        follow_redirects=False,
    )
    assert talked.status_code == 303
    after = client.get("/")
    assert "Are you there?" in after.text
    assert "Across the counter" in after.text
    first_id = client.get("/api/chat").json()["conversation_id"]
    another = client.post("/another", follow_redirects=False)
    assert another.status_code == 303
    assert another.headers["location"].startswith("/?c=")
    second_page = client.get(another.headers["location"])
    assert 'id="log" class="sheet empty"' in second_page.text
    resumed = client.get(f"/?c={first_id}")
    assert "Are you there?" in resumed.text
    assert "Across the counter" in resumed.text
    assert 'class="slip on"' in resumed.text


def test_signup_html_requires_plan_field(client):
    page = client.get("/signup")
    assert 'name="plan"' in page.text
    assert "starter" in page.text
    assert "pro" in page.text
    assert "enterprise" in page.text
    assert "free" not in page.text.lower() or "paid-only" in page.text.lower()


def test_signed_in_user_survives_empty_database(client, stub_llm):
    signup(client, plan="starter")
    from botz import store

    with store._connect() as conn:
        conn.execute("DELETE FROM messages")
        conn.execute("DELETE FROM conversations")
        conn.execute("DELETE FROM invoices")
        conn.execute("DELETE FROM notices")
        conn.execute("DELETE FROM settings")
        conn.execute("DELETE FROM custom_models")
        conn.execute("DELETE FROM reset_tokens")
        conn.execute("DELETE FROM users")
    home = client.get("/")
    assert home.status_code == 200
    assert 'id="talk"' in home.text
    talked = client.post(
        "/talk",
        data={"content": "Still here.", "model_id": DEFAULT_MODEL},
        follow_redirects=False,
    )
    assert talked.status_code == 303
    live = client.get("/")
    assert "Still here." in live.text
    assert "Across the counter" in live.text


def test_chat_without_stub_is_service_unavailable(client):
    signup(client)
    failed = client.post("/api/chat", json={"content": "Ping."})
    assert failed.status_code in {502, 503}
