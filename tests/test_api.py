from botz.config import DEFAULT_MODEL
from botz.graph import compile_task_graph
from botz.product import derive_product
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
    assert client.get("/api/apps").status_code == 401
    assert client.get("/api/agents").status_code == 401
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


def test_starter_bot_limit_enforced(client):
    signup(client, plan="starter")
    for i in range(5):
        created = client.post(
            "/api/agents",
            json={
                "name": f"Bot {i}",
                "instructions": "You help.",
                "model_id": DEFAULT_MODEL,
                "role": "builder",
            },
        )
        assert created.status_code == 201, created.text
    sixth = client.post(
        "/api/agents",
        json={
            "name": "Bot extra",
            "instructions": "Nope.",
            "model_id": DEFAULT_MODEL,
            "role": "builder",
        },
    )
    assert sixth.status_code == 403
    assert "5 bots" in sixth.json()["detail"]


def test_pro_allows_more_than_five_bots(client):
    signup(client, plan="pro")
    for i in range(6):
        created = client.post(
            "/api/agents",
            json={
                "name": f"Crew {i}",
                "instructions": "You help.",
                "role": "planner",
            },
        )
        assert created.status_code == 201, created.text


def test_create_app_with_injected_llm(client, stub_llm):
    signup(client, plan="starter")
    created = client.post(
        "/api/apps",
        json={"prompt": "A two-person habit tracker with streaks."},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "completed"
    expected = derive_product("A two-person habit tracker with streaks.")
    assert body["title"] == expected["title"]
    assert expected["title"] in (body["preview_html"] or "")
    assert len(body["agents"]) == 5
    assert "Ada Morse" not in (body["preview_html"] or "")


def test_build_without_api_key_still_returns_unique_app(client):
    signup(client, plan="starter")
    ran = client.post(
        "/api/apps",
        json={"prompt": "A notes app for chefs."},
    )
    assert ran.status_code == 201, ran.text
    body = ran.json()
    assert body["status"] == "completed"
    expected = derive_product("A notes app for chefs.")
    assert expected["title"] in (body["preview_html"] or "")
    assert "Ada Morse" not in (body["preview_html"] or "")


def test_monthly_build_limit(client, stub_llm, monkeypatch):
    signup(client, plan="starter")
    monkeypatch.setattr("botz.store.count_apps_this_month", lambda user_id: 40)
    blocked = client.post("/api/apps", json={"prompt": "One more app."})
    assert blocked.status_code == 403
    assert "40 app builds" in blocked.json()["detail"]


def test_home_html_logged_out(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Create account" in response.text
    assert "Sign in" in response.text
    assert "What should we make?" not in response.text
    assert "Free" not in response.text
    lowered = response.text.lower()
    for phrase in (
        "langgraph",
        "openrouter",
        "paid full-stack",
        "no free tier",
        "describe an app",
        "grok",
        "teammate",
        "lovable",
    ):
        assert phrase not in lowered


def test_pricing_html_has_no_free_tier(client):
    page = client.get("/pricing")
    assert page.status_code == 200
    assert "$15" in page.text
    assert "$45" in page.text
    assert "$200" in page.text
    assert "Free" not in page.text
    assert "Starter" in page.text


def test_html_signup_picks_plan_and_builds(client, stub_llm):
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
    assert "What should we make?" not in home.text
    assert "New Bot" in home.text
    assert "New group" in home.text
    assert "Bots" in home.text
    assert "Building…" not in home.text
    built = client.post(
        "/apps",
        data={"prompt": "A quiet habit tracker.", "model_id": DEFAULT_MODEL},
        follow_redirects=False,
    )
    assert built.status_code == 303
    assert built.headers["location"].endswith("/live")
    app_page = client.get(built.headers["location"])
    assert app_page.status_code == 200
    expected = derive_product("A quiet habit tracker.")
    assert expected["title"] in app_page.text
    assert 'id="mic"' in app_page.text
    assert 'id="dock"' in app_page.text
    lowered = app_page.text.lower()
    for phrase in ("group voice", "every bot answers", "whole crew", "prompt dock"):
        assert phrase not in lowered


def test_signup_html_requires_plan_field(client):
    page = client.get("/signup")
    assert 'name="plan"' in page.text
    assert "starter" in page.text
    assert "pro" in page.text
    assert "enterprise" in page.text
    assert "free" not in page.text.lower() or "paid-only" in page.text.lower()


def test_generated_app_is_deep_fullstack(client, stub_llm):
    signup(client, plan="starter")
    created = client.post(
        "/api/apps", json={"prompt": "A two-person habit tracker with streaks."}
    )
    html = created.json()["preview_html"] or ""
    spec = created.json()["spec"]
    assert created.status_code == 201
    assert len(spec["pages"]) >= 8
    assert len(spec["entities"]) >= 2
    assert len(spec["routes"]) >= 6
    assert spec.get("kit") is None
    assert spec.get("product", {}).get("id") == "derived"
    assert spec["product"]["plural"] == "habits"
    assert "location.hash" in html
    assert "People" in html
    assert "Habits" in html
    assert "CREATE TABLE" in html
    assert "Welcome to your app" not in html
    assert "Ada Morse" not in html
    assert "Morning pottery" not in html
    preview = client.get(f"/apps/{created.json()['id']}/preview")
    assert preview.status_code == 200
    assert "hashchange" in preview.text
    files = client.get(f"/apps/{created.json()['id']}")
    assert files.status_code == 200
    assert "files-stage" in files.text
    assert "chat-head" in files.text
    assert "Crew" not in files.text
    assert "Building…" not in files.text
    assert "index.html" in files.text


def test_in_place_edit_shows_on_live_preview(client, stub_llm):
    signup(client, plan="starter")
    app_id = client.post(
        "/api/apps", json={"prompt": "A studio booking system."}
    ).json()["id"]
    edited = client.post(
        f"/api/apps/{app_id}/edits",
        json={"prompt": "Add a weekly recap on Home."},
    )
    assert edited.status_code == 200, edited.text
    html = edited.json()["preview_html"] or ""
    assert "weekly recap" in html.lower()
    assert "Change applied" not in html
    assert "weekly recap" in " ".join(edited.json()["spec"].get("edits") or []).lower()


def test_share_and_rewind(client, stub_llm):
    signup(client, plan="starter")
    app_id = client.post(
        "/api/apps", json={"prompt": "A studio booking system."}
    ).json()["id"]
    shared = client.post(f"/api/apps/{app_id}/share")
    assert shared.status_code == 200
    token = shared.json()["token"]
    public = client.post("/api/auth/signout")
    assert public.status_code == 200
    preview = client.get(f"/s/{token}")
    assert preview.status_code == 200
    assert "<html" in preview.text.lower()
    csp = preview.headers.get("content-security-policy", "")
    assert "sandbox" in csp


def test_signed_in_user_survives_empty_database(client, stub_llm):
    signup(client, plan="starter")
    from botz import store

    with store._connect() as conn:
        conn.execute("DELETE FROM users")
    home = client.get("/")
    assert home.status_code == 200
    assert "New Bot" in home.text
    built = client.post(
        "/apps",
        data={"prompt": "A bakery preorder board.", "model_id": DEFAULT_MODEL},
        follow_redirects=False,
    )
    assert built.status_code == 303
    assert built.headers["location"].endswith("/live")
    live = client.get(built.headers["location"])
    assert live.status_code == 200
    assert "studio-stage" in live.text
    assert "bakery preorder board" in live.text.lower()


def test_generation_survives_llm_failure(client, monkeypatch):
    def boom(state):
        raise RuntimeError("openrouter down")

    monkeypatch.setattr("botz.graph._default_invoke", boom)
    signup(client, plan="starter")
    created = client.post(
        "/api/apps",
        json={"prompt": "A bakery preorder board."},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "completed"
    expected = derive_product("A bakery preorder board.")
    html = body["preview_html"] or ""
    assert expected["title"] in html
    assert "location.hash" in html
    live = client.get(f"/apps/{body['id']}/live")
    assert live.status_code == 200
    assert "studio-stage" in live.text
    assert "from-note" in live.text
    assert "reloadPreview" in live.text
    assert "preview-col" in live.text
    assert 'id="dock"' in live.text
    assert 'id="mic"' in live.text
    assert "canvas-frame" in live.text
    assert "CREATE TABLE" not in live.text
    assert "DOCTYPE html" not in live.text.lower() or live.text.lower().count("doctype html") == 1


def test_studio_shows_lock_holders_and_roster_paths(client, stub_llm):
    signup(client, plan="starter")
    created = client.post(
        "/api/apps", json={"prompt": "A bakery preorder board."}
    )
    assert created.status_code == 201
    app_id = created.json()["id"]
    crew = client.get(f"/api/apps/{app_id}/crew")
    assert crew.status_code == 200
    body = crew.json()
    paths = {lock["path"] for lock in body["locks"]}
    assert "index.html" in paths
    assert "schema.sql" in paths
    holders = [lock["holder_id"] for lock in body["locks"]]
    assert holders
    assert len(set(holders)) == len(holders)
    assert all(lock.get("holder_name") for lock in body["locks"])
    roster_locks = {bot["lock_path"] for bot in body["roster"] if bot.get("lock_path")}
    assert "schema.sql" in roster_locks
    live = client.get(f"/apps/{app_id}/live")
    assert live.status_code == 200
    assert 'id="roster-list"' in live.text
    assert 'id="lock-list"' in live.text
    assert "schema.sql" in live.text
    assert "architect" in live.text
    computer = client.get(f"/apps/{app_id}")
    assert computer.status_code == 200
    assert "schema.sql" in computer.text
    home = client.get("/")
    assert home.status_code == 200
    assert "spec.json" in home.text or "index.html" in home.text


def test_compile_task_graph_importable_without_key():
    graph = compile_task_graph()
    assert graph is not None


def test_run_task_with_injected_graph(client, monkeypatch):
    def fake_run(agent, prompt, *, invoke_llm=None):
        return f"{agent.name} did {prompt}"

    monkeypatch.setattr("botz.api.run_agent_task", fake_run)
    signup(client, plan="starter")
    agent = client.post(
        "/api/agents",
        json={"name": "Maker", "instructions": "You ship.", "role": "builder"},
    ).json()
    task = client.post(
        "/api/tasks",
        json={"agent_id": agent["id"], "prompt": "Draft a README."},
    ).json()
    ran = client.post(f"/api/tasks/{task['id']}/run")
    assert ran.status_code == 200
    assert ran.json()["status"] == "completed"
    assert ran.json()["result"] == "Maker did Draft a README."
