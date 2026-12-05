from tests.conftest import signup


def test_chat_page_has_optional_voice(client, stub_llm):
    signup(client, plan="starter")
    page = client.get("/")
    assert page.status_code == 200
    assert 'id="mic"' in page.text
    assert 'id="said"' in page.text
    assert "/static/voice.js" in page.text
    script = client.get("/static/voice.js")
    assert script.status_code == 200
    js = script.text
    assert "webkitSpeechRecognition" in js
    assert "SpeechRecognition" in js
    assert "speechSynthesis" in js
    assert "voiceschanged" in js
    assert "getVoices" in js
    assert "pause" in js and "resume" in js
    assert "__botzUtterances" in js
    chat = client.get("/static/chat.js")
    assert chat.status_code == 200
    assert "/api/chat" in chat.text
    assert "/api/chat/new" in chat.text
    assert "conversation_id" in chat.text
    assert '"voice"' in chat.text or "'voice'" in chat.text
    lowered = page.text.lower()
    for phrase in ("group voice", "every bot answers", "whole crew", "talk to the whole crew"):
        assert phrase not in lowered
