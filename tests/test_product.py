from pathlib import Path

from botz.product import LAYOUTS, derive_product, looks_like_spoken_edit
from botz.preview import fallback_app
from tests.conftest import signup


def test_derived_products_are_unique_per_prompt():
    habit = derive_product("A two-person habit tracker with streaks.")
    studio = derive_product("A studio booking system.")
    stock = derive_product("An inventory ledger for a warehouse.")
    assert habit["id"] == "derived"
    assert studio["id"] == "derived"
    assert habit["noun"] != studio["noun"]
    assert habit["plural"] == "habits"
    assert studio["plural"] == "bookings"
    assert stock["noun"] in {"inventory", "item", "ledger", "warehouse"}
    assert habit["accent"] != studio["accent"] or habit["layout"] != studio["layout"]
    assert habit["layout"] != studio["layout"] or habit["statuses"] != studio["statuses"]
    assert habit["records"][0]["title"] != studio["records"][0]["title"]
    assert habit["people"][0]["name"] != "Ada Morse"
    assert studio["people"][0]["name"] != "Ada Morse"
    assert habit["people"][0]["role"] == "Habit"
    assert studio["people"][0]["role"] == "Booking"
    assert "on-track" not in habit["statuses"]
    assert habit["records"][0]["status"] in habit["statuses"]


def test_same_prompt_is_stable():
    first = derive_product("A two-person habit tracker with streaks.")
    second = derive_product("A two-person habit tracker with streaks.")
    assert first["digest"] == second["digest"]
    assert first["records"] == second["records"]
    assert first["accent"] == second["accent"]


def test_layouts_are_distinct():
    assert LAYOUTS == ("rail", "top", "split", "stack", "board")
    shell = Path("botz/shells/fullstack.html").read_text(encoding="utf-8")
    for name in LAYOUTS:
        assert f"body.{name}" in shell
    assert "grid-template-columns: 220px 1fr" in shell
    assert "grid-template-columns: 1fr 220px" in shell
    assert "body.stack .rail button.active" in shell
    assert "repeat(3, 1fr)" in shell
    habit = derive_product("A two-person habit tracker with streaks.")
    html = fallback_app(title="", summary="", pages=[], prompt="A two-person habit tracker with streaks.")
    assert f'class="{habit["layout"]}"' in html
    seen = {derive_product(f"unique product seed {n}").get("layout") for n in range(40)}
    assert len(seen) >= 3
    assert seen <= set(LAYOUTS)
    assert "function screenHomeBoard" in shell
    assert "class='kanban'" in shell
    assert "class='home-split'" in shell
    assert "class='lead'" in shell
    assert "function screenHomeTop" in shell
    assert "function screenHomeStack" in shell
    assert "function screenRecordsBoard" in shell
    assert "function screenRecordsRows" in shell
    assert "function screenRecordsTable" in shell
    assert "layout === \"board\" || layout === \"top\"" in shell
    assert "layout === \"top\" || layout === \"stack\"" in shell


def test_fallback_is_unique_and_not_a_kit():
    html = fallback_app(
        title="",
        summary="",
        pages=[],
        prompt="A studio booking system for a pottery yard.",
    )
    assert "Bookings" in html
    assert "/api/bookings" in html
    assert "CREATE TABLE bookings" in html
    assert "Morning pottery" not in html
    assert "Ada Morse" not in html
    assert "Welcome to your app" not in html
    assert "class='cards'" in html
    assert 'data-layer="app"' not in html
    assert "Schema and API routes published" not in html
    assert "looked through the board" not in html


def test_spoken_edit_cues():
    assert looks_like_spoken_edit("Add a weekly recap on Home.")
    assert looks_like_spoken_edit("Rename the workspace Foundry.")
    assert not looks_like_spoken_edit("What should we ship first?")


def test_group_voice_can_apply_a_spoken_change(client, stub_llm):
    signup(client, plan="starter")
    app_id = client.post(
        "/api/apps", json={"prompt": "A two-person habit tracker with streaks."}
    ).json()["id"]
    talked = client.post(
        f"/api/apps/{app_id}/talk",
        json={"transcript": "Add a weekly recap on Home.", "mode": "group"},
    )
    assert talked.status_code == 200, talked.text
    body = talked.json()
    assert body["mode"] == "group"
    assert len(body["replies"]) >= 2
    assert body["applied_edit"] is True
    preview = client.get(f"/apps/{app_id}/preview")
    assert preview.status_code == 200
    assert "weekly recap" in preview.text.lower()
    assert 'data-edit' in preview.text or "botz-change" in preview.text
