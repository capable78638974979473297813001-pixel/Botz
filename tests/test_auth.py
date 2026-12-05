from botz.auth import (
    hash_password,
    read_session,
    read_session_fields,
    sign_session,
    verify_password,
)


def test_password_roundtrip():
    stored = hash_password("password123")
    assert stored.startswith("pbkdf2_sha256$")
    assert verify_password("password123", stored)
    assert not verify_password("wrong-password", stored)


def test_session_sign_and_read():
    token = sign_session("abc123", secret="test-secret")
    assert read_session(token, secret="test-secret") == "abc123"
    assert read_session(token, secret="other") is None
    assert read_session("tampered.sig", secret="test-secret") is None


def test_session_carries_email_and_plan():
    token = sign_session(
        "abc123", secret="test-secret", email="dev@example.com", plan="starter"
    )
    fields = read_session_fields(token, secret="test-secret")
    assert fields == {"id": "abc123", "email": "dev@example.com", "plan": "starter"}
    assert read_session(token, secret="test-secret") == "abc123"
