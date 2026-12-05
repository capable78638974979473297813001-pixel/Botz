"""LangGraph: one agent runs one task.

START → run → END

The run node calls OpenRouter with the agent's instructions and the task
prompt. Tests inject `invoke_llm` so the graph can be compiled and executed
without OPENROUTER_API_KEY.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from botz.domain import Agent


class TaskState(TypedDict, total=False):
    agent_name: str
    instructions: str
    model_id: str
    task_prompt: str
    result: str


InvokeFn = Callable[[TaskState], str]


def _default_invoke(state: TaskState) -> str:
    from botz.llm import complete

    return complete(
        instructions=state["instructions"],
        prompt=state["task_prompt"],
        model_id=state["model_id"],
    )


def compile_task_graph(*, invoke_llm: InvokeFn | None = None):
    """Compile the single-node task graph.

    Compiling does not need an API key. The LLM is only called when the
    graph is invoked and no `invoke_llm` is supplied.
    """
    invoke = invoke_llm or _default_invoke

    def run(state: TaskState) -> dict[str, str]:
        return {"result": invoke(state)}

    builder = StateGraph(TaskState)
    builder.add_node("run", run)
    builder.add_edge(START, "run")
    builder.add_edge("run", END)
    return builder.compile()


def run_agent_task(
    agent: Agent,
    prompt: str,
    *,
    invoke_llm: InvokeFn | None = None,
) -> str:
    """Run one task for one agent through the graph. Returns the model output."""
    graph = compile_task_graph(invoke_llm=invoke_llm)
    output = graph.invoke(
        {
            "agent_name": agent.name,
            "instructions": agent.instructions,
            "model_id": agent.model_id,
            "task_prompt": prompt,
        }
    )
    return output.get("result") or ""
