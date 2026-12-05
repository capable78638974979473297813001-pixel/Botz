"""Shared test fixtures. Never require a real OpenRouter key.

CI may inject OPENROUTER_API_KEY from GitHub Actions secrets. Autouse fixtures
clear it so mocked tests stay hermetic and still pass when the secret is unset.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from botz.api import app


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("BOTZ_DB_PATH", str(tmp_path / "botz.db"))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)


@pytest.fixture
def client():
    return TestClient(app)


def fake_llm(state: dict) -> str:
    """Deterministic stand-in for OpenRouter. No network, no key."""
    stage = state.get("stage")
    instructions = state.get("instructions") or ""
    if stage == "plan" or "Return JSON only" in instructions:
        return json.dumps(
            {
                "title": "Habit Garden",
                "summary": "A quiet tracker for two people.",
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
                "pages": [{"name": "Home", "purpose": "Landing and streaks."}],
            }
        )
    if stage == "assemble" or "You assemble a Botz preview" in instructions:
        return (
            "<!DOCTYPE html><html><body><h1>Habit Garden</h1>"
            "<p>Built by Botz.</p></body></html>"
        )
    if stage == "voice" or state.get("group"):
        role = state.get("role") or "crew"
        name = state.get("agent_name") or "bot"
        return (
            f"{name} here, speaking as {role} with the whole crew. "
            f"I heard you, and I will stay on {role} work this turn."
        )
    name = state.get("agent_name") or state.get("role") or "agent"
    return f"{name} contributed to {state.get('task_prompt', '')[:40]}"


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
