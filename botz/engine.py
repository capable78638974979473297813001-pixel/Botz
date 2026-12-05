"""App engine writes: exclusive locks + role stickiness."""

from __future__ import annotations

from botz.domain import Agent, FileWrite, LockBusyError, RoleViolationError
from botz.locks import DEFAULT_WAIT, claim_path, exclusive_path
from botz.roles import assert_role_may_write, owner_role_for
from botz import store


def agents_on_app(app_id: str, agents: list[Agent] | None = None) -> list[Agent]:
    if agents:
        return list(agents)
    app = store.get_app(app_id)
    scoped = store.list_agents(app.user_id, app_id)
    return scoped or store.list_agents(app.user_id)


def agent_for_role(role: str | None, agents: list[Agent]) -> Agent | None:
    if not role:
        return None
    for agent in agents:
        if agent.role == role:
            return agent
    return None


def write_file(
    app_id: str,
    agent: Agent,
    path: str,
    content: str,
    *,
    wait_seconds: float = DEFAULT_WAIT,
    hold: bool = False,
    already_locked: bool = False,
    agents: list[Agent] | None = None,
) -> FileWrite:
    """Write a workspace file if the bot's role owns it and the path is free.

    Out-of-role edits are reassigned to the owning-role bot when one exists,
    otherwise rejected. If another bot holds the lock, wait, then leave the
    file with the holder (status reassigned). hold=True keeps the exclusive
    lock after the write so the computer panel can show who is in the file.
    """
    roster = agents_on_app(app_id, agents)
    try:
        cleaned = assert_role_may_write(agent.role, path)
    except RoleViolationError as exc:
        owner = agent_for_role(exc.owner_role, roster)
        if owner is not None and owner.id != agent.id:
            result = write_file(
                app_id,
                owner,
                path,
                content,
                wait_seconds=wait_seconds,
                hold=hold,
                agents=roster,
            )
            return FileWrite(
                path=result.path,
                status="reassigned",
                writer_id=result.writer_id,
                owner_role=exc.owner_role,
                reason=(
                    f"{agent.role} cannot edit {exc.path}; "
                    f"reassigned to {owner.name} ({owner.role})"
                    + (f": {result.reason}" if result.reason else "")
                ),
            )
        return FileWrite(
            path=exc.path,
            status="rejected",
            writer_id=None,
            owner_role=exc.owner_role,
            reason=str(exc),
        )

    if already_locked:
        store.put_file(app_id, cleaned, content, agent.id)
        return FileWrite(
            path=cleaned,
            status="wrote",
            writer_id=agent.id,
            owner_role=agent.role,
        )

    try:
        if hold:
            claim_path(app_id, cleaned, agent.id, wait_seconds=wait_seconds)
            store.put_file(app_id, cleaned, content, agent.id)
            return FileWrite(
                path=cleaned,
                status="wrote",
                writer_id=agent.id,
                owner_role=agent.role,
            )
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
