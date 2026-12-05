"""App engine writes: exclusive locks + role stickiness."""

from __future__ import annotations

from botz.domain import Agent, FileWrite, LockBusyError, RoleViolationError
from botz.locks import DEFAULT_WAIT, exclusive_path
from botz.roles import assert_role_may_write, owner_role_for
from botz import store


def write_file(
    app_id: str,
    agent: Agent,
    path: str,
    content: str,
    *,
    wait_seconds: float = DEFAULT_WAIT,
) -> FileWrite:
    """Write a workspace file if the bot's role owns it and the path is free.

    Out-of-role edits are rejected (reassigned to the owning role).
    If another bot holds the lock, wait, then reassign the write to the holder.
    """
    try:
        cleaned = assert_role_may_write(agent.role, path)
    except RoleViolationError as exc:
        return FileWrite(
            path=exc.path,
            status="rejected",
            writer_id=None,
            owner_role=exc.owner_role,
            reason=str(exc),
        )
    try:
        with exclusive_path(app_id, cleaned, agent.id, wait_seconds=wait_seconds):
            store.put_file(app_id, cleaned, content, agent.id)
            return FileWrite(
                path=cleaned,
                status="wrote",
                writer_id=agent.id,
                owner_role=agent.role,
            )
    except LockBusyError as exc:
        return FileWrite(
            path=cleaned,
            status="reassigned",
            writer_id=exc.holder_id,
            owner_role=owner_role_for(cleaned),
            reason=str(exc),
        )
