"""OpenRouter LLM client (OpenAI-compatible)."""

from __future__ import annotations

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from botz.config import OPENROUTER_BASE_URL, get_api_key


def _as_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
        return "".join(parts)
    return str(content)


def complete(
    instructions: str,
    prompt: str,
    model_id: str,
    *,
    max_tokens: int = 4096,
    timeout: float = 25,
) -> str:
    """Call OpenRouter with the agent's role and the task prompt."""
    llm = ChatOpenAI(
        model=model_id,
        api_key=get_api_key(),
        base_url=OPENROUTER_BASE_URL,
        temperature=0.7,
        max_tokens=max_tokens,
        timeout=timeout,
        max_retries=0,
        default_headers={
            "HTTP-Referer": "https://github.com/capable78638974979473297813001-pixel/Botz",
            "X-Title": "Botz",
        },
    )
    message = llm.invoke(
        [
            SystemMessage(content=instructions),
            HumanMessage(content=prompt),
        ]
    )
    return _as_text(message.content).strip()
