from pathlib import Path

from botz.__main__ import LISTEN_HOST, listen_host_port


ROOT = Path(__file__).resolve().parents[1]


def test_listen_binds_all_interfaces_and_port_env(monkeypatch):
    monkeypatch.setenv("PORT", "10000")
    host, port = listen_host_port()
    assert host == LISTEN_HOST == "0.0.0.0"
    assert port == 10000


def test_listen_defaults_when_port_unset(monkeypatch):
    monkeypatch.delenv("PORT", raising=False)
    host, port = listen_host_port()
    assert host == "0.0.0.0"
    assert port == 8000


def test_render_yaml_asks_dashboard_for_openrouter_key():
    text = (ROOT / "render.yaml").read_text()
    assert "runtime: python" in text
    assert "startCommand: python -m botz" in text
    assert "healthCheckPath: /health" in text
    assert "OPENROUTER_API_KEY" in text
    assert "sync: false" in text
    assert "sk-or-" not in text
    assert "generateValue: true" in text
    assert "PYTHON_VERSION" not in text
    python_version = (ROOT / ".python-version").read_text().strip()
    assert python_version == "3.12"
