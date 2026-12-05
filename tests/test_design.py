from pathlib import Path

from botz.design import DESIGN_RULES, FORBIDDEN_UI, TOKENS, load_skill, ui_contract
from botz.product import derive_product
from botz.prompts import planner_instructions, turn_instructions, turn_prompt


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


def test_product_chrome_is_light_messaging_shell():
    css = Path("botz/static/style.css").read_text(encoding="utf-8")
    assert "--paper: #F4F4F1" in css
    assert "[data-theme=\"dark\"]" in css
    assert TOKENS["paper"].lower() == "#f4f4f1"
    assert "never App/API/Data demo tabs" in " ".join(DESIGN_RULES)
    assert "grid-template-columns: var(--sidebar-w) minmax(0, 1fr)" in css
    assert "from-note" in css
    assert "files-stage" in css
    assert ".face" in css
    assert ".roster" not in css or ".row" in css
    assert "dark-brooding" in FORBIDDEN_UI
    assert "#FFF8EE" not in css
    assert "Nunito" not in css


def test_builder_prompt_names_layout():
    product = derive_product("A studio booking system.")
    text = turn_prompt(
        user_prompt="A studio booking system.",
        role="builder",
        messages=[],
        outline="pages: home",
        path="apps/studio.html",
        product=product,
    )
    assert f"layout: {product['layout']}" in text
    assert f"Match layout '{product['layout']}'" in text
    assert "stack, or board" in text
    assert "status kanban" in text
    assert "List, people, and reports follow it too" in text
