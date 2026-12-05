from botz.chrome import FACE_COLORS, SHAPES, attention_for, face_for, voice_for
from tests.conftest import signup


def test_faces_are_stable_and_varied():
    first = face_for("agent-a")
    assert first == face_for("agent-a")
    assert first["shape"] in SHAPES
    assert first["color"] in FACE_COLORS
    other = face_for("agent-b")
    assert first != other or face_for("agent-c") != first
    seen = {face_for(f"bot-{n}")["shape"] for n in range(40)}
    assert len(seen) >= 4


def test_attention_from_task_status():
    class Task:
        def __init__(self, status):
            self.status = status

    assert attention_for([]) == ""
    assert attention_for([Task("running")]) == "working"
    assert attention_for([Task("pending")]) == "needs"
    assert attention_for([Task("failed")]) == "needs"
    assert attention_for([Task("completed")]) == ""
    assert attention_for([Task("completed")], busy=True) == "working"


def test_voice_for_is_stable_and_varied():
    first = voice_for("agent-a")
    assert first == voice_for("agent-a")
    assert 0.7 <= first["rate"] <= 1.3
    assert 0.6 <= first["pitch"] <= 2.0
    assert 0 <= first["slot"] < 8
    slots = {voice_for(f"bot-{n}")["slot"] for n in range(40)}
    pitches = {voice_for(f"bot-{n}")["pitch"] for n in range(40)}
    assert len(slots) >= 4
    assert len(pitches) >= 4


def test_studio_html_has_roster_and_no_grok_claim(client):
    signup(client)
    home = client.get("/")
    assert home.status_code == 200
    text = home.text
    assert 'class="rail"' in text
    assert 'class="app-shell"' in text
    assert "New Bot" in text
    assert "New group" in text
    assert "data-theme" in text
    assert "Grok" not in text
    assert "teammate" not in text.lower()
    assert "What should we make?" not in text
    assert "/static/studio.js" in text
    assert 'id="palette"' in text
    assert 'id="jump"' in text
    studio = client.get("/static/studio.js")
    assert studio.status_code == 200
    assert "metaKey" in studio.text
    assert "ctrlKey" in studio.text
    assert 'toLowerCase() === "k"' in studio.text
    assert 'toLowerCase() === "b"' in studio.text
    assert 'toLowerCase() === "d"' in studio.text
    bot = client.post(
        "/agents",
        data={"name": "Scout", "role": "planner"},
        follow_redirects=False,
    )
    assert bot.status_code == 303
    assert bot.headers["location"].startswith("/agents/")
    page = client.get(bot.headers["location"])
    assert page.status_code == 200
    assert "Scout" in page.text
    assert "face" in page.text
    assert "planner" in page.text
    assert 'id="mic"' in page.text
    assert 'aria-label="Talk"' in page.text
    assert 'tabindex="-1"' not in page.text
    assert "/static/voice.js" in page.text


def test_tools_page_lists_locks_and_roles(client):
    signup(client)
    page = client.get("/tools")
    assert page.status_code == 200
    assert "Exclusive file locks" in page.text
    assert "Role stickiness" in page.text
    assert "OpenRouter" in page.text
    assert "Planner" in page.text
