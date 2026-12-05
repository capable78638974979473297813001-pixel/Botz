import pytest

from botz.auth import hash_password
from botz.config import DEFAULT_MODEL
from botz.domain import RoleViolationError
from botz.engine import write_file
from botz.roles import assert_role_may_write, path_for_prompt, roles_for_edit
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


def test_out_of_role_write_is_reassigned_to_owner():
    user = store.create_user("reassign@example.com", hash_password("password123"), "starter")
    app = store.create_app(user.id, "A clinic board.", DEFAULT_MODEL)
    builder = store.create_agent(
        user.id, "Bo", "You build.", DEFAULT_MODEL, role="builder", app_id=app.id
    )
    architect = store.create_agent(
        user.id, "Ari", "You architect.", DEFAULT_MODEL, role="architect", app_id=app.id
    )
    result = write_file(
        app.id, builder, "schema.sql", "CREATE TABLE notes(id TEXT);", hold=True
    )
    assert result.status == "reassigned"
    assert result.writer_id == architect.id
    assert result.owner_role == "architect"
    stored = store.get_file(app.id, "schema.sql")
    assert "CREATE TABLE notes" in stored.content
    assert stored.updated_by == architect.id
    locks = store.list_file_locks(app.id)
    assert len(locks) == 1
    assert locks[0].holder_id == architect.id
    assert locks[0].path == "schema.sql"


def test_path_for_prompt_and_edit_roles():
    assert path_for_prompt("builder", "please edit schema.sql") == "schema.sql"
    assert path_for_prompt("builder", "make home warmer") == "index.html"
    assert path_for_prompt("architect", "please edit schema.sql") == "schema.sql"
    assert roles_for_edit("please edit schema.sql") == ("architect",)
    assert roles_for_edit("make home warmer") == ("designer", "builder")
    assert roles_for_edit("styles.css and schema.sql") == ("architect", "designer")
