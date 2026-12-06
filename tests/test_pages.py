from tests.conftest import signup

PUBLIC = (
    "/",
    "/signin",
    "/signup",
    "/plans",
    "/pricing",
    "/forgot",
    "/help",
    "/help/start",
    "/help/chat",
    "/help/voice",
    "/help/history",
    "/help/plans",
    "/help/models",
    "/help/usage",
    "/help/billing",
    "/help/account",
    "/help/search",
    "/help/notices",
    "/help/privacy",
    "/privacy",
    "/terms",
    "/contact",
    "/status",
)

DESK = (
    "/",
    "/conversations",
    "/archive",
    "/search",
    "/account",
    "/account/email",
    "/account/password",
    "/account/session",
    "/account/delete",
    "/settings",
    "/settings/model",
    "/settings/voice",
    "/models",
    "/models/custom",
    "/billing",
    "/billing/plans",
    "/billing/invoices",
    "/usage",
    "/usage/conversations",
    "/usage/models",
    "/notices",
    "/help",
    "/privacy",
    "/terms",
    "/contact",
    "/status",
)

GUARD = (
    "/conversations",
    "/account",
    "/settings",
    "/billing",
    "/usage",
    "/models",
    "/notices",
    "/search",
    "/archive",
)


def test_public_pages_fill_the_gate(client):
    for path in PUBLIC:
        page = client.get(path)
        assert page.status_code == 200, path
        assert "Botz" in page.text
        assert "Sign in" in page.text
        assert "Create account" in page.text
        assert "Free" not in page.text


def test_desk_pages_need_a_session(client):
    for path in GUARD:
        page = client.get(path, follow_redirects=False)
        assert page.status_code == 303, path
        assert page.headers["location"] == "/signin"


def test_desk_pages_work(client, stub_llm):
    signup(client, plan="pro")
    client.post("/api/chat", json={"content": "A quiet line about bread."})
    for path in DESK:
        page = client.get(path)
        assert page.status_code == 200, path
        assert "Botz" in page.text
        assert 'id="tabs"' in page.text
        assert 'id="another"' in page.text
        assert "studio-stage" not in page.text.lower()
        assert "lovable" not in page.text.lower()


def test_account_email_and_password(client):
    signup(client)
    bad = client.post(
        "/account/email",
        data={"email": "new@example.com", "password": "wrong-password"},
        follow_redirects=False,
    )
    assert bad.status_code == 303
    assert "error=" in bad.headers["location"]
    changed = client.post(
        "/account/email",
        data={"email": "new@example.com", "password": "password123"},
        follow_redirects=False,
    )
    assert changed.status_code == 303
    assert client.get("/account").text.count("new@example.com")
    pw = client.post(
        "/account/password",
        data={"password": "password123", "new_password": "password456"},
        follow_redirects=False,
    )
    assert pw.status_code == 303
    client.post("/api/auth/signout")
    denied = client.post(
        "/api/auth/signin",
        json={"email": "new@example.com", "password": "password123"},
    )
    assert denied.status_code == 401
    ok = client.post(
        "/api/auth/signin",
        json={"email": "new@example.com", "password": "password456"},
    )
    assert ok.status_code == 200


def test_usage_billing_search_and_archive(client, stub_llm):
    signup(client, plan="starter")
    sent = client.post("/api/chat", json={"content": "Find this needle in the ledger."})
    convo_id = sent.json()["conversation_id"]
    usage = client.get("/usage")
    assert usage.status_code == 200
    assert "Find this needle" in usage.text
    assert client.get("/api/usage").json()["messages_this_month"] == 1
    search = client.get("/search", params={"q": "needle"})
    assert search.status_code == 200
    assert "Find this needle" in search.text
    billed = client.get("/billing")
    assert billed.status_code == 200
    assert "Starter" in billed.text
    assert "$15" in billed.text
    invoices = client.get("/api/invoices").json()["invoices"]
    assert invoices
    assert invoices[0]["amount_usd"] == 15
    detail = client.get(f"/billing/invoices/{invoices[0]['id']}")
    assert detail.status_code == 200
    assert "Recorded" in detail.text
    archived = client.post(
        f"/conversations/{convo_id}/archive", follow_redirects=False
    )
    assert archived.status_code == 303
    hold = client.get("/archive")
    assert "Find this needle" in hold.text
    assert client.get("/conversations").text.count("Find this needle") == 0
    client.post(f"/conversations/{convo_id}/restore", follow_redirects=False)
    assert "Find this needle" in client.get("/conversations").text


def test_custom_model_and_settings(client):
    signup(client)
    added = client.post(
        "/models/custom",
        data={"model_id": "acme/desk-special", "label": "Desk special"},
        follow_redirects=False,
    )
    assert added.status_code == 303
    catalog = client.get("/models")
    assert "Desk special" in catalog.text
    assert "acme/desk-special" in catalog.text
    client.post("/settings/model", data={"default_model": "acme/desk-special"})
    client.post(
        "/settings/voice",
        data={"voice_input": "on", "speak_replies": "on"},
    )
    me = client.get("/api/me").json()
    assert me["settings"]["default_model"] == "acme/desk-special"
    assert me["settings"]["speak_replies"] is True
    page = client.get("/")
    assert 'data-speak="1"' in page.text


def test_forgot_reset_contact_export_delete(client):
    signup(client, email="keep@example.com")
    client.post("/api/auth/signout")
    looked = client.post("/forgot", data={"email": "keep@example.com"})
    assert looked.status_code == 200
    assert "/reset/" in looked.text
    token = looked.text.split("/reset/")[1].split('"')[0].split("<")[0]
    reset = client.post(
        f"/reset/{token}",
        data={"password": "newpass99"},
        follow_redirects=False,
    )
    assert reset.status_code == 303
    signed = client.post(
        "/api/auth/signin",
        json={"email": "keep@example.com", "password": "newpass99"},
    )
    assert signed.status_code == 200
    note = client.post(
        "/contact",
        data={"email": "keep@example.com", "body": "A stored note from the desk."},
    )
    assert note.status_code == 200
    assert "Stored." in note.text
    dumped = client.get("/account/export")
    assert dumped.status_code == 200
    body = dumped.json()
    assert body["email"] == "keep@example.com"
    assert "conversations" in body
    gone = client.post(
        "/account/delete",
        data={"password": "newpass99"},
        follow_redirects=False,
    )
    assert gone.status_code == 303
    assert client.get("/api/me").status_code == 401


def test_plan_change_writes_invoice_and_notice(client):
    signup(client, plan="starter")
    client.post("/plan", data={"plan": "enterprise"}, follow_redirects=False)
    invoices = client.get("/api/invoices").json()["invoices"]
    assert any(item["plan"] == "enterprise" and item["amount_usd"] == 200 for item in invoices)
    notices = client.get("/notices")
    assert notices.status_code == 200
    assert "Enterprise" in notices.text
    assert "Billing" in notices.text or "Plan" in notices.text
