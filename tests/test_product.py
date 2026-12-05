from botz.product import looks_like_spoken_edit, pick_kit
from botz.preview import fallback_app
from tests.conftest import signup


def test_kits_follow_the_prompt():
    assert pick_kit("A two-person habit tracker with streaks.")["id"] == "habits"
    assert pick_kit("A studio booking system.")["id"] == "studio"
    assert pick_kit("An inventory ledger for a warehouse.")["id"] == "inventory"
    assert pick_kit("A notes app for chefs.")["id"] == "kitchen"


def test_studio_fallback_uses_bookings():
    html = fallback_app(
        title="Yard",
        summary="Sessions on the board.",
        pages=[],
        prompt="A studio booking system.",
    )
    assert "Bookings" in html
    assert "/api/bookings" in html
    assert "CREATE TABLE bookings" in html
    assert "Morning pottery" in html
    assert "Records" not in html or "Bookings" in html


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
    assert "Change applied" in preview.text
    assert "weekly recap" in preview.text.lower()
