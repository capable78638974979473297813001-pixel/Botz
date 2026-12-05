"""OpenRouter and app configuration.

Secrets come from the environment. Never commit an API key.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()

OPENROUTER_API_KEY_ENV = "OPENROUTER_API_KEY"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

# Inexpensive default. Any OpenRouter model id works on paid plans; stronger models cost more.
DEFAULT_MODEL = "openai/gpt-4o-mini"

DEFAULT_DB_PATH = "data/botz.db"
DB_PATH_ENV = "BOTZ_DB_PATH"
SECRET_ENV = "BOTZ_SECRET"
DEFAULT_SECRET = "botz-dev-secret-change-me"


class ConfigError(RuntimeError):
    """Missing or invalid configuration."""


@dataclass(frozen=True)
class ModelOption:
    id: str
    label: str
    cost: str
    notes: str = ""


# Optional catalog shown in the UI. Paid plans can still paste any OpenRouter model id.
# Stronger models (Fable 5.2, Opus, o1, and similar) cost more than the default.
MODEL_CATALOG: tuple[ModelOption, ...] = (
    ModelOption(
        id="openai/gpt-4o-mini",
        label="GPT-4o mini",
        cost="low",
        notes="Cheap default for everyday tasks.",
    ),
    ModelOption(
        id="openai/gpt-4o",
        label="GPT-4o",
        cost="medium",
        notes="Stronger general model; costs more than mini.",
    ),
    ModelOption(
        id="anthropic/claude-3.5-sonnet",
        label="Claude 3.5 Sonnet",
        cost="medium",
        notes="Stronger reasoning and writing; costs more than mini.",
    ),
    ModelOption(
        id="openai/o1",
        label="OpenAI o1",
        cost="high",
        notes="Frontier reasoning; similar class to Fable 5.2 — costs more.",
    ),
)


def get_api_key() -> str:
    """Return OPENROUTER_API_KEY or raise a clear error."""
    key = os.environ.get(OPENROUTER_API_KEY_ENV, "").strip()
    if not key:
        raise ConfigError(
            "OPENROUTER_API_KEY is not set. On Render, add it under the "
            "service Environment page. Locally, copy .env.example to .env. "
            "Get a key at https://openrouter.ai/keys"
        )
    return key


def db_path() -> str:
    return os.environ.get(DB_PATH_ENV, DEFAULT_DB_PATH)


def session_secret() -> str:
    return os.environ.get(SECRET_ENV, DEFAULT_SECRET).strip() or DEFAULT_SECRET


def known_model_ids() -> frozenset[str]:
    return frozenset(model.id for model in MODEL_CATALOG)
