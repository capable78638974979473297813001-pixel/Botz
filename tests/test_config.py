import os

from botz.config import (
    DEFAULT_MODEL,
    MODEL_CATALOG,
    OPENROUTER_API_KEY_ENV,
    OPENROUTER_BASE_URL,
    ConfigError,
    get_api_key,
    known_model_ids,
)
from botz.plans import PAID_PLANS, PLANS, get_plan


def test_default_model_is_cheap_openrouter_id():
    assert DEFAULT_MODEL == "openai/gpt-4o-mini"
    assert DEFAULT_MODEL in known_model_ids()


def test_catalog_notes_that_stronger_models_cost_more():
    notes = " ".join(model.notes.lower() for model in MODEL_CATALOG)
    labels = " ".join(f"{model.label} {model.cost} {model.notes}" for model in MODEL_CATALOG)
    assert "cost" in notes
    assert "fable 5.2" in labels.lower() or "fable 5.2" in notes


def test_openrouter_base_url_and_env_name():
    assert OPENROUTER_API_KEY_ENV == "OPENROUTER_API_KEY"
    assert OPENROUTER_BASE_URL == "https://openrouter.ai/api/v1"


def test_get_api_key_missing(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    try:
        get_api_key()
        raise AssertionError("expected ConfigError")
    except ConfigError as exc:
        message = str(exc)
        assert "OPENROUTER_API_KEY" in message
        assert "Environment" in message


def test_get_api_key_present(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    assert get_api_key() == "test-key"


def test_mocked_suite_hides_ci_injected_key():
    """CI may set secrets.OPENROUTER_API_KEY; autouse fixtures must still hide it."""
    assert not os.environ.get("OPENROUTER_API_KEY", "").strip()


def test_paid_plans_only():
    assert PAID_PLANS == ("starter", "pro", "enterprise")
    assert "free" not in PLANS
    assert get_plan("starter").price_usd == 15
    assert get_plan("pro").price_usd == 45
    assert get_plan("enterprise").price_usd == 200
