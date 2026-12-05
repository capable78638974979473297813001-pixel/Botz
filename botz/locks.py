"""Exclusive per-path file locks. Two bots never edit the same file at once."""

from __future__ import annotations

import time
from contextlib import contextmanager
from collections.abc import Iterator

from botz.domain import FileLock, LockBusyError
from botz.roles import normalize_path
from botz import store

DEFAULT_WAIT = 0.4
POLL = 0.02


def claim_path(
    app_id: str,
    path: str,
    holder_id: str,
    *,
    wait_seconds: float = 0.0,
) -> FileLock:
    """Claim an exclusive lock. Same holder may re-enter. Others wait, then fail."""
    cleaned = normalize_path(path)
    deadline = time.monotonic() + max(0.0, wait_seconds)
    while True:
        try:
            return store.claim_file_lock(app_id, cleaned, holder_id)
        except LockBusyError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(POLL)


def release_path(app_id: str, path: str, holder_id: str) -> bool:
    cleaned = normalize_path(path)
    return store.release_file_lock(app_id, cleaned, holder_id)


def reassign_path(app_id: str, path: str, new_holder_id: str) -> FileLock:
    """Move an existing lock to another bot (coordinator only)."""
    cleaned = normalize_path(path)
    return store.reassign_file_lock(app_id, cleaned, new_holder_id)


@contextmanager
def exclusive_path(
    app_id: str,
    path: str,
    holder_id: str,
    *,
    wait_seconds: float = DEFAULT_WAIT,
) -> Iterator[FileLock]:
    lock = claim_path(app_id, path, holder_id, wait_seconds=wait_seconds)
    try:
        yield lock
    finally:
        release_path(app_id, path, holder_id)
