# Botz

Named autonomous agents on [LangGraph](https://github.com/langchain-ai/langgraph), using [OpenRouter](https://openrouter.ai) as the LLM provider.

This repo is the **foundations**: create an agent, give it a task, run that task through a small LangGraph graph. Later work (per-agent computers, agent-to-agent messaging, shared tools) is out of scope here.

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

The server binds to `0.0.0.0` and `$PORT` (default `8000`). Open http://127.0.0.1:8000

You can also use the JSON API:

```bash
curl -s localhost:8000/api/agents -H 'content-type: application/json' \
  -d '{"name":"Scout","instructions":"You research.","model_id":"openai/gpt-4o-mini"}'
```

## Models

The default model is `openai/gpt-4o-mini` (inexpensive). Any OpenRouter model id works. Stronger models such as **Fable 5.2**, Claude Opus, and o1 **cost more**.

The UI lists a few options; you can paste any OpenRouter id instead.

## Persistence

Agents and tasks are stored in SQLite (`data/botz.db` by default, overridable with `BOTZ_DB_PATH`). Local files are ephemeral on many hosts (including Render), so this is a starting point, not production storage.

## Tests

Tests compile and run the graph with an injected fake LLM. They do **not** need `OPENROUTER_API_KEY`.

```bash
pytest
```
