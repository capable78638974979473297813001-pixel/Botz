# Botz

Full-stack apps on [LangGraph](https://github.com/langchain-ai/langgraph), using [OpenRouter](https://openrouter.ai). Hosted on Render.

A paid plan, one prompt, and a role-bound crew writes **backend + frontend + data** — unique to the prompt, never a habit/studio/inventory kit. You land **inside** the app. Type a change, or talk to every bot at once. Exclusive file locks. Light, warm product chrome: prompt-first home, chat beside a live preview canvas, prompt dock.

## Plans (USD/month)

Payments are **not charged in v1**. The plan is stored on the user and **limits are enforced in the API**. Paid-only: no free tier.

| Plan | Price | Bots | Builds / month |
| --- | ---: | --- | --- |
| Starter | $15 | Up to 5 | 40 |
| Pro | $45 | Unlimited | 500 |
| Enterprise | $200 | Unlimited | Unlimited |

## Secrets

Live Render already has `OPENROUTER_API_KEY`. Never paste the key in chat. Tests use a fake LLM and do not need the key.

## Run

```bash
python -m botz
```

Binds to `0.0.0.0` and `$PORT` (default `8000`).

## Tests

```bash
pytest
```
