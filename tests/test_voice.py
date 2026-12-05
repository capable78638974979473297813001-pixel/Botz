from tests.conftest import signup


def test_group_voice_every_bot_answers(client, stub_llm):
    signup(client, plan="starter")
    created = client.post(
        "/api/apps",
        json={"prompt": "A two-person habit tracker with streaks."},
    )
    assert created.status_code == 201, created.text
    app_id = created.json()["id"]
    talked = client.post(
        f"/api/apps/{app_id}/talk",
        json={"transcript": "What should we ship first?", "mode": "group"},
    )
    assert talked.status_code == 200, talked.text
    body = talked.json()
    assert body["mode"] == "group"
    assert len(body["replies"]) >= 2
    roles = {item["role"] for item in body["replies"]}
    assert len(roles) >= 2
    assert len(body["spoken_playlist"]) == len(body["replies"])
    speakers = [msg["role"] for msg in body["messages"] if msg.get("voice")]
    assert speakers.count("user") >= 1
    assert len([role for role in speakers if role != "user"]) >= 2
    voiced = [item["voice"] for item in body["replies"] if item.get("voice")]
    assert len(voiced) == len(body["replies"])
    keys = {(item["pitch"], item["slot"]) for item in voiced}
    assert len(keys) >= 2


def test_voice_rejects_one_at_a_time_mode(client, stub_llm):
    signup(client, plan="starter")
    app_id = client.post(
        "/api/apps", json={"prompt": "An inventory ledger."}
    ).json()["id"]
    one = client.post(
        f"/api/apps/{app_id}/talk",
        json={"transcript": "Hi", "mode": "ask"},
    )
    assert one.status_code == 400
    assert "group" in one.json()["detail"].lower()


def test_live_page_has_group_voice_controls(client, stub_llm):
    signup(client, plan="starter")
    built = client.post(
        "/apps",
        data={"prompt": "A quiet habit tracker.", "model_id": "openai/gpt-4o-mini"},
        follow_redirects=False,
    )
    assert built.status_code == 303
    assert built.headers["location"].endswith("/live")
    page = client.get(built.headers["location"])
    assert page.status_code == 200
    assert 'id="mic"' in page.text
    assert 'class="wave"' in page.text
    assert 'id="computer-pin"' in page.text
    assert "/static/voice.js" in page.text
    assert 'sandbox="allow-scripts allow-forms' in page.text
    assert "studio-stage" in page.text
    assert page.text.count('class="from-user"') == 1
    assert "preview-col" in page.text
    assert 'id="dock"' in page.text
    assert "/edits" in page.text
    script = client.get("/static/voice.js")
    assert script.status_code == 200
    js = script.text
    assert "/talk" in js
    assert "webkitSpeechRecognition" in js
    assert "SpeechRecognition" in js
    assert "speechSynthesis" in js
    assert "voiceschanged" in js
    assert "getVoices" in js
    assert "pause" in js and "resume" in js
    assert "__botzUtterances" in js
    assert 'mode: "group"' in js or "mode: 'group'" in js
    lowered = page.text.lower()
    for phrase in ("group voice", "every bot answers", "whole crew", "talk to the whole crew"):
        assert phrase not in lowered


def test_talk_defaults_to_group_mode(client, stub_llm):
    signup(client, plan="starter")
    app_id = client.post(
        "/api/apps", json={"prompt": "A field notes ledger."}
    ).json()["id"]
    talked = client.post(
        f"/api/apps/{app_id}/talk",
        json={"transcript": "What is each of you shipping?"},
    )
    assert talked.status_code == 200, talked.text
    body = talked.json()
    assert body["mode"] == "group"
    assert len(body["replies"]) >= 2
