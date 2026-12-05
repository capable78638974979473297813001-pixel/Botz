from botz.design import DESIGN_RULES, FORBIDDEN_UI, load_skill, ui_contract
from botz.prompts import planner_instructions, turn_instructions


def test_ui_skill_file_exists():
    text = load_skill("ui")
    assert "must look designed by a person" in text.lower() or "never generic" in text.lower()
    assert "AI-made" in text or "AI-made" in ui_contract()


def test_engine_prompts_bind_design_rules():
    planner = planner_instructions(["planner", "builder"])
    builder = turn_instructions("builder", "Bo", "You implement.")
    contract = ui_contract()
    for rule in DESIGN_RULES:
        assert rule in contract
        assert rule in planner or rule in contract
    assert "Generated UIs must not look generic or AI-made." in builder
    assert "UI SKILL" in planner
    for cue in FORBIDDEN_UI:
        assert cue in contract


def test_graph_stores_ui_contract_on_app(client, stub_llm):
    from tests.conftest import signup

    signup(client)
    created = client.post("/api/apps", json={"prompt": "A studio booking system."})
    assert created.status_code == 201, created.text
    spec = created.json()["spec"]
    assert spec is not None
    rules = " ".join(spec.get("ui_rules") or [])
    assert "must not look generic or ai-made" in rules.lower()
    assert "UI SKILL" in (spec.get("ui_contract") or "")
