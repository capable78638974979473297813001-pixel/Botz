import json

from botz.auth import hash_password
from botz.config import DEFAULT_MODEL
from botz.domain import Agent
from botz.graph import (
    CREW_STAGES,
    compile_app_builder_graph,
    compile_task_graph,
    run_agent_task,
    run_app_edit,
)
from botz import store
from tests.conftest import fake_llm


def _fake_task_llm(state: dict) -> str:
    return (
        f"{state['agent_name']} ({state['model_id']}) "
        f"followed {state['instructions']!r} on {state['task_prompt']!r}"
    )


def test_compile_does_not_need_api_key():
    graph = compile_task_graph()
    spec = graph.get_graph()
    assert "run" in spec.nodes


def test_graph_has_start_run_end():
    graph = compile_task_graph(invoke_llm=_fake_task_llm)
    spec = graph.get_graph()
    node_ids = set(spec.nodes)
    assert "run" in node_ids
    edge_pairs = {(edge.source, edge.target) for edge in spec.edges}
    assert ("__start__", "run") in edge_pairs
    assert ("run", "__end__") in edge_pairs


def test_invoke_with_injected_llm_does_not_need_api_key():
    graph = compile_task_graph(invoke_llm=_fake_task_llm)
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
        user_id="u1",
        app_id=None,
        name="Writer",
        role="builder",
        instructions="You write short copy.",
        model_id="openai/gpt-4o-mini",
        created_at="2026-01-01T00:00:00+00:00",
    )
    result = run_agent_task(agent, "Pitch Botz.", invoke_llm=_fake_task_llm)
    assert "Writer" in result
    assert "Pitch Botz." in result
    assert "You write short copy." in result


def test_builder_graph_shape():
    graph = compile_app_builder_graph()
    spec = graph.get_graph()
    node_ids = set(spec.nodes)
    assert {"plan", "spawn", "crew", "assemble"} <= node_ids
    edge_pairs = {(edge.source, edge.target) for edge in spec.edges}
    assert ("__start__", "plan") in edge_pairs
    assert ("plan", "spawn") in edge_pairs
    assert ("spawn", "crew") in edge_pairs
    assert ("crew", "assemble") in edge_pairs
    assert ("assemble", "__end__") in edge_pairs


def test_builder_graph_runs_without_api_key():
    user = store.create_user(
        "builder@example.com", hash_password("password123"), "starter"
    )
    app = store.create_app(user.id, "A habit tracker.", DEFAULT_MODEL)
    graph = compile_app_builder_graph(invoke_llm=fake_llm)
    output = graph.invoke(
        {
            "user_id": user.id,
            "app_id": app.id,
            "prompt": app.prompt,
            "model_id": DEFAULT_MODEL,
            "plan_id": "starter",
            "available_roles": [
                "planner",
                "architect",
                "designer",
                "builder",
                "reviewer",
            ],
        }
    )
    from botz.product import derive_product

    expected = derive_product(app.prompt)
    assert output["title"] == expected["title"]
    assert expected["title"] in output["preview_html"]
    assert "<h1" in output["preview_html"]
    assert "location.hash" in output["preview_html"]
    assert "Ada Morse" not in output["preview_html"]
    assert len(output["pages"]) >= 8
    assert len(output["agent_ids"]) == 5
    assert store.count_agents(user.id) == 5
    assert "assembled" in output["stages"]
    locks = store.list_file_locks(app.id)
    paths = {lock.path: lock.holder_id for lock in locks}
    assert set(paths) >= {
        "spec.json",
        "schema.sql",
        "styles.css",
        "index.html",
        "review.md",
    }
    assert len(set(paths.values())) == len(paths)
    writes = output.get("writes") or []
    assert {item["status"] for item in writes} == {"wrote"}
    spec = json.loads(output["spec_json"])
    assert spec.get("locks")
    assert spec.get("coordination")


def test_crew_stages_run_architect_with_designer():
    assert ("architect", "designer") in CREW_STAGES
    assert CREW_STAGES[0] == ("planner",)
    assert CREW_STAGES[-1] == ("reviewer",)


def test_edit_mentions_schema_reassigns_to_architect():
    user = store.create_user(
        "edit-role@example.com", hash_password("password123"), "starter"
    )
    app = store.create_app(user.id, "A clinic board.", DEFAULT_MODEL)
    graph = compile_app_builder_graph(invoke_llm=fake_llm)
    graph.invoke(
        {
            "user_id": user.id,
            "app_id": app.id,
            "prompt": app.prompt,
            "model_id": DEFAULT_MODEL,
            "plan_id": "starter",
            "available_roles": [
                "planner",
                "architect",
                "designer",
                "builder",
                "reviewer",
            ],
        }
    )
    output = run_app_edit(
        user, app.id, "Change schema.sql to add notes TEXT.", invoke_llm=fake_llm
    )
    writes = output.get("writes") or []
    schema_writes = [item for item in writes if item["path"] == "schema.sql"]
    assert schema_writes
    assert all(item["owner_role"] == "architect" for item in schema_writes)
    architect = next(
        agent for agent in store.list_agents(user.id) if agent.role == "architect"
    )
    assert store.get_file(app.id, "schema.sql").updated_by == architect.id
    holders = {
        lock.path: lock.holder_id for lock in store.list_file_locks(app.id)
    }
    assert holders.get("schema.sql") == architect.id
