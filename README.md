# Botz

Multi-agent coordination on [LangGraph](https://github.com/langchain-ai/langgraph), using [OpenRouter](https://openrouter.ai). Hosted on Render.

Roster of bots, 1:1 threads, group chats, tools, and exclusive file locks. Two bots cannot share a file. Role stickiness is enforced in the domain: out-of-role work is rejected or reassigned to the owning bot. The studio roster, group thread, and computer panel show who holds a lock and who is working. Talk from the composer; every bot in the group answers, each with a distinct voice.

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
