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

Local development reads `OPENROUTER_API_KEY` from `.env` (via python-dotenv). Get a key at [openrouter.ai/keys](https://openrouter.ai/keys). Never commit `.env` or paste a real key into the repo.

```
OPENROUTER_API_KEY=sk-or-...
```

## Hosted Botz (Render)

The live app does **not** read GitHub Actions secrets. Paste `OPENROUTER_API_KEY` on the **Render service Environment page**, not in this repo and not in chat.

`render.yaml` describes the web service. It binds to `0.0.0.0:$PORT`. The key is declared with `sync: false` so Render prompts for it in the dashboard.

### Add the OpenRouter key on Render

1. Open [Render Dashboard](https://dashboard.render.com) and select the **botz** web service.
2. Go to **Environment**.
3. **Add Environment Variable**.
4. Key: `OPENROUTER_API_KEY` (must match exactly).
5. Value: the same OpenRouter key you already have. Save.
6. Redeploy if Render does not deploy automatically after save.

Until that variable is set, the site still boots (`GET /health` is ok) but builds and agent runs fail with a missing-key error.

Free Render web services **spin down** after idle time and **lose local files** on restart. The default SQLite path `data/botz.db` is ephemeral. Accounts and generated apps will not survive a spin-down until a paid disk or Postgres is added. Python is pinned in `.python-version` (not `PYTHON_VERSION=3.12`, which Render rejects).

Blueprint apply (after this file is on the branch Render uses):

[Apply Blueprint](https://dashboard.render.com/blueprint/new?repo=https://github.com/capable78638974979473297813001-pixel/Botz)

## GitHub Actions secret

CI reads the same name from GitHub Actions secrets (`secrets.OPENROUTER_API_KEY`). That value is **only for GitHub Actions**. It is not injected into Render or any other host.

To add it for CI (repo admin):

1. Open the repository on GitHub.
2. **Settings → Secrets and variables → Actions**.
3. **New repository secret**.
4. Name: `OPENROUTER_API_KEY` (must match exactly).
5. Value: your OpenRouter key. Save.

If the secret is missing, GitHub injects an empty value. Mocked tests still pass.

## Run

```bash
python -m botz
```

Binds to `0.0.0.0` and `$PORT` (default `8000`).

## Tests

Graphs, locks, roles, UI skills, and group voice run with a fake LLM. They do **not** need `OPENROUTER_API_KEY` locally or in CI. The test fixtures strip the env var even when GitHub Actions injects the secret, so mocked tests stay hermetic.

```bash
pytest
```
