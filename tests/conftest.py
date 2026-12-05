"""Shared test fixtures. Never require a real OpenRouter key."""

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
