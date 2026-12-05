import pytest

from botz.auth import hash_password
from botz.config import DEFAULT_MODEL
from botz.domain import RoleViolationError
from botz.engine import write_file
from botz.roles import assert_role_may_write
from botz import store


def test_builder_cannot_write_schema():
    with pytest.raises(RoleViolationError):
        assert_role_may_write("builder", "schema.sql")


def test_out_of_role_write_is_rejected():
    user = store.create_user("roles@example.com", hash_password("password123"), "starter")
    app = store.create_app(user.id, "A clinic board.", DEFAULT_MODEL)
    builder = store.create_agent(
        user.id, "Bo", "You build.", DEFAULT_MODEL, role="builder", app_id=app.id
    )
    result = write_file(app.id, builder, "schema.sql", "CREATE TABLE x(id TEXT);")
    assert result.status == "rejected"
    assert result.owner_role == "architect"


def test_reviewer_cannot_write_index():
    with pytest.raises(RoleViolationError):
        assert_role_may_write("reviewer", "index.html")
