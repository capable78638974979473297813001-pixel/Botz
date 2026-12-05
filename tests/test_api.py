from botz.config import DEFAULT_MODEL
from botz.graph import compile_task_graph


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_models_catalog(client):
    response = client.get("/api/models")
    body = response.json()
    assert body["default"] == DEFAULT_MODEL
    ids = [model["id"] for model in body["models"]]
    assert DEFAULT_MODEL in ids
    assert "fable 5.2" in body["note"].lower()


def test_create_agent_and_task_json(client):
    created = client.post(
        "/api/agents",
        json={
            "name": "Scout",
            "instructions": "You research quietly.",
            "model_id": DEFAULT_MODEL,
        },
    )
    assert created.status_code == 201
    agent = created.json()
    task = client.post(
        "/api/tasks",
        json={"agent_id": agent["id"], "prompt": "List two risks."},
    )
    assert task.status_code == 201
    assert task.json()["agent_id"] == agent["id"]
    assert task.json()["status"] == "pending"


def test_run_task_with_injected_graph(client, monkeypatch):
    def fake_run(agent, prompt, *, invoke_llm=None):
        return f"{agent.name} did {prompt}"

    monkeypatch.setattr("botz.api.run_agent_task", fake_run)
    agent = client.post(
        "/api/agents",
        json={"name": "Maker", "instructions": "You ship.", "model_id": DEFAULT_MODEL},
    ).json()
    task = client.post(
        "/api/tasks",
        json={"agent_id": agent["id"], "prompt": "Draft a README."},
    ).json()
    ran = client.post(f"/api/tasks/{task['id']}/run")
    assert ran.status_code == 200
    assert ran.json()["status"] == "completed"
    assert ran.json()["result"] == "Maker did Draft a README."


def test_home_html(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Create an agent" in response.text
    assert DEFAULT_MODEL in response.text


def test_html_create_agent_and_task(client):
    created = client.post(
        "/agents",
        data={
            "name": "Writer",
            "instructions": "You write short copy.",
            "model_id": DEFAULT_MODEL,
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    agent_path = created.headers["location"]
    page = client.get(agent_path)
    assert page.status_code == 200
    assert "Writer" in page.text
    agent_id = agent_path.rsplit("/", 1)[-1]
    task = client.post(
        f"/agents/{agent_id}/tasks",
        data={"prompt": "Write a slogan."},
        follow_redirects=False,
    )
    assert task.status_code == 303
    task_page = client.get(task.headers["location"])
    assert "Write a slogan." in task_page.text


def test_run_without_api_key_returns_503(client):
    agent = client.post(
        "/api/agents",
        json={
            "name": "Scout",
            "instructions": "You research.",
            "model_id": DEFAULT_MODEL,
        },
    ).json()
    task = client.post(
        "/api/tasks",
        json={"agent_id": agent["id"], "prompt": "List two risks."},
    ).json()
    ran = client.post(f"/api/tasks/{task['id']}/run")
    assert ran.status_code == 503
    assert "OPENROUTER_API_KEY" in ran.json()["detail"]


def test_compile_task_graph_importable_without_key():
    graph = compile_task_graph()
    assert graph is not None
