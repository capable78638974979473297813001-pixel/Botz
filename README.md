# Botz

Full-stack apps on [LangGraph](https://github.com/langchain-ai/langgraph), using [OpenRouter](https://openrouter.ai).

This is not a generic AI app builder. A paid plan, one prompt, and a role-bound crew generates **backend + frontend + data** — at least eight working screens, schema, and API. You are then dropped **inside** the product. Type a change in place, or **talk to every bot at once** (group voice). Exclusive file locks, human UI rules, rewind, brand kits, and share links are built into the engine.

## Plans (USD/month)

Payments are **not charged in v1**. The plan is stored on the user and **limits are enforced in the API**. Paid-only: no free tier.

| Plan | Price | Bots | Builds / month |
| --- | ---: | --- | --- |
| Starter | $15 | Up to 5 | 40 |
| Pro | $45 | Unlimited | 500 |
| Enterprise | $200 | Unlimited | Unlimited |

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

Set `OPENROUTER_API_KEY` in `.env` (get a key at [openrouter.ai/keys](https://openrouter.ai/keys)). Never commit `.env`.

```
OPENROUTER_API_KEY=sk-or-...
```

## Run

```bash
python -m botz
```

Binds to `0.0.0.0` and `$PORT` (default `8000`).

## Tests

Graphs, locks, roles, UI skills, and group voice run with a fake LLM. They do **not** need `OPENROUTER_API_KEY`.

```bash
pytest
```
