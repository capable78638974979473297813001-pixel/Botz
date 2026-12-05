"""Shared test fixtures. Never require a real OpenRouter key.

CI may inject OPENROUTER_API_KEY from GitHub Actions secrets. Autouse fixtures
clear it so mocked tests stay hermetic and still pass when the secret is unset.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from botz.api import app
from botz.preview import fallback_app
from botz.product import derive_product


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("BOTZ_DB_PATH", str(tmp_path / "botz.db"))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)


@pytest.fixture
def client():
    return TestClient(app)


def _user_prompt(state: dict) -> str:
    text = str(state.get("task_prompt") or state.get("prompt") or "")
    if "User request:" in text:
        return text.split("User request:", 1)[1].split("\n\n", 1)[0].strip()
    return text.strip()


def fake_llm(state: dict) -> str:
    """Deterministic stand-in for OpenRouter. Unique per prompt. No network, no key."""
    stage = state.get("stage")
    role = state.get("role") or ""
    instructions = state.get("instructions") or ""
    path = str(state.get("path") or "")
    prompt = _user_prompt(state)
    product = derive_product(prompt)
    css = (
        f":root{{--paper:{product['paper']};--ink:{product['ink']};"
        f"--accent:{product['accent']};--danger:{product['danger']};}}"
        "body{background:var(--paper);color:var(--ink);}"
    )
    html = fallback_app(
        title=product["title"],
        summary=product["summary"],
        pages=product["pages"],
        prompt=prompt,
    )
    if stage == "plan" or "Return JSON only" in instructions:
        return json.dumps(
            {
                "title": product["title"],
                "summary": product["summary"],
                "roles": [
                    {
                        "role": "planner",
                        "name": "Maya",
                        "instructions": "You plan the product.",
                    },
                    {
                        "role": "architect",
                        "name": "Ari",
                        "instructions": "You design structure.",
                    },
                    {
                        "role": "designer",
                        "name": "Dee",
                        "instructions": "You specify the look.",
                    },
                    {
                        "role": "builder",
                        "name": "Bo",
                        "instructions": "You implement HTML.",
                    },
                    {
                        "role": "reviewer",
                        "name": "Ree",
                        "instructions": "You review quality.",
                    },
                ],
                "pages": product["pages"],
                "entities": product["entities"],
                "routes": product["routes"],
            }
        )
    if stage == "assemble" or "You assemble a Botz preview" in instructions:
        return html
    if path.endswith(".html") or ((role == "builder" or "index.html" in instructions) and not path):
        task = str(state.get("task_prompt") or "")
        if "IN-PLACE EDIT" in task and prompt:
            note = f"<p data-edit='1'>{prompt}</p>"
            if "</body>" in html:
                html = html.replace("</body>", note + "</body>", 1)
            else:
                html += note
        return html
    if path.endswith(".js"):
        return "document.addEventListener('hashchange', function () {});"
    if path.endswith(".css") or ((role == "designer" or "styles.css" in instructions) and not path):
        return css
    if path.endswith(".sql") or ((role == "architect" or "schema.sql" in instructions) and not path):
        return product["schema"]
    if path.endswith(".json") and "api" in path:
        return json.dumps({"routes": product["routes"]})
    if path.endswith(".json"):
        return json.dumps(
            {
                "title": product["title"],
                "summary": product["summary"],
                "pages": product["pages"],
                "entities": product["entities"],
                "routes": product["routes"],
            }
        )
    if path.endswith(".md"):
        return product["summary"]
    if stage == "voice" or state.get("group"):
        name = state.get("agent_name") or "bot"
        spoken_role = state.get("role") or "crew"
        return f"{name} ({spoken_role}): {prompt[:80]}"
    name = state.get("agent_name") or state.get("role") or "agent"
    return f"{name} contributed to {prompt[:40]}"


@pytest.fixture
def stub_llm(monkeypatch):
    monkeypatch.setattr("botz.graph._default_invoke", fake_llm)
    return fake_llm


def signup(
    client: TestClient,
    email: str = "dev@example.com",
    password: str = "password123",
    plan: str = "starter",
):
    response = client.post(
        "/api/auth/signup",
        json={"email": email, "password": password, "plan": plan},
    )
    assert response.status_code == 201, response.text
    return response.json()
