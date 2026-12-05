from botz.config import DEFAULT_MODEL
from botz.domain import Agent
from botz.graph import compile_task_graph, run_agent_task


def _fake_llm(state: dict) -> str:
    return (
        f"{state['agent_name']} ({state['model_id']}) "
        f"followed {state['instructions']!r} on {state['task_prompt']!r}"
    )


def test_compile_does_not_need_api_key():
    graph = compile_task_graph()
    spec = graph.get_graph()
    assert "run" in spec.nodes


def test_graph_has_start_run_end():
    graph = compile_task_graph(invoke_llm=_fake_llm)
    spec = graph.get_graph()
    node_ids = set(spec.nodes)
    assert "run" in node_ids
    edge_pairs = {(edge.source, edge.target) for edge in spec.edges}
    assert ("__start__", "run") in edge_pairs
    assert ("run", "__end__") in edge_pairs


def test_invoke_with_injected_llm_does_not_need_api_key():
    graph = compile_task_graph(invoke_llm=_fake_llm)
    output = graph.invoke(
        {
            "agent_name": "Scout",
            "instructions": "You research.",
            "model_id": DEFAULT_MODEL,
            "task_prompt": "Find three facts.",
        }
    )
    assert "Scout" in output["result"]
    assert "Find three facts." in output["result"]
    assert DEFAULT_MODEL in output["result"]


def test_run_agent_task_uses_agent_fields():
    agent = Agent(
        id="a1",
        name="Writer",
        instructions="You write short copy.",
        model_id="openai/gpt-4o-mini",
        created_at="2026-01-01T00:00:00+00:00",
    )
    result = run_agent_task(agent, "Pitch Botz.", invoke_llm=_fake_llm)
    assert "Writer" in result
    assert "Pitch Botz." in result
    assert "You write short copy." in result
