"""Shared test fixtures. Never require a real OpenRouter key.

CI may inject OPENROUTER_API_KEY from GitHub Actions secrets. Autouse fixtures
clear it so mocked tests stay hermetic and still pass when the secret is unset.
"""

from __future__ import annotations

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


def fake_llm(instructions: str, prompt: str, model_id: str) -> str:
    """Deterministic stand-in for OpenRouter. No network, no key."""
    last = prompt.rsplit("You:", 1)[-1]
    last = last.replace("Botz:", "").strip()
    snippet = last.split("\n", 1)[0].strip()[:160]
    return f"Across the counter: {snippet}"


@pytest.fixture
def stub_llm(monkeypatch):
    monkeypatch.setattr("botz.chat._default_invoke", fake_llm)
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
