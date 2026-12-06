# Botz

A conversation on [OpenRouter](https://openrouter.ai). Hosted on Render.

Type or talk. Threads stay. Account, billing, usage, and help sit around the conversation. Paid-only.

## Plans (USD/month)

Payments are **not charged in v1**. The plan is stored on the user and **limits are enforced in the API**. Paid-only: no free tier.

| Plan | Price | Messages / month |
| --- | ---: | --- |
| Starter | $15 | 40 |
| Pro | $45 | 500 |
| Enterprise | $200 | Unlimited |

Any OpenRouter model id works on paid plans; stronger models cost more.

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
