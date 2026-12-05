import threading

import pytest

from botz.auth import hash_password
from botz.config import DEFAULT_MODEL
from botz.domain import LockBusyError
from botz.engine import write_file
from botz.locks import claim_path, release_path
from botz import store


def _setup():
    user = store.create_user("locks@example.com", hash_password("password123"), "pro")
    app = store.create_app(user.id, "A ledger.", DEFAULT_MODEL)
    a = store.create_agent(user.id, "Bo", "You build.", DEFAULT_MODEL, role="builder", app_id=app.id)
    b = store.create_agent(user.id, "Kai", "You also build.", DEFAULT_MODEL, role="builder", app_id=app.id)
    return user, app, a, b


def test_two_bots_cannot_hold_same_path():
    _user, app, a, b = _setup()
    lock = claim_path(app.id, "index.html", a.id)
    assert lock.holder_id == a.id
    with pytest.raises(LockBusyError) as caught:
        claim_path(app.id, "index.html", b.id, wait_seconds=0)
    assert caught.value.holder_id == a.id
    release_path(app.id, "index.html", a.id)
    other = claim_path(app.id, "index.html", b.id)
    assert other.holder_id == b.id


def test_same_bot_reenters_lock():
    _user, app, a, _b = _setup()
    first = claim_path(app.id, "index.html", a.id)
    again = claim_path(app.id, "index.html", a.id)
    assert first.holder_id == again.holder_id == a.id
    release_path(app.id, "index.html", a.id)


def test_write_reassigns_when_locked():
    _user, app, a, b = _setup()
    claim_path(app.id, "index.html", a.id)
    result = write_file(app.id, b, "index.html", "<html></html>", wait_seconds=0)
    assert result.status in {"reassigned", "rejected"}
    release_path(app.id, "index.html", a.id)


def test_write_hold_keeps_lock_and_blocks_the_other_bot():
    _user, app, a, b = _setup()
    first = write_file(app.id, a, "index.html", "<html>one</html>", hold=True)
    assert first.status == "wrote"
    locks = store.list_file_locks(app.id)
    assert len(locks) == 1
    assert locks[0].holder_id == a.id
    other = write_file(
        app.id, b, "index.html", "<html>two</html>", wait_seconds=0, hold=True
    )
    assert other.status == "reassigned"
    assert other.writer_id == a.id
    assert store.get_file(app.id, "index.html").content == "<html>one</html>"
    assert store.get_file(app.id, "index.html").updated_by == a.id


def test_hold_on_different_files_is_allowed():
    _user, app, a, b = _setup()
    designer = store.create_agent(
        _user.id, "Dee", "You design.", DEFAULT_MODEL, role="designer", app_id=app.id
    )
    assert write_file(app.id, a, "index.html", "<html></html>", hold=True).status == "wrote"
    assert write_file(app.id, designer, "styles.css", "body{}", hold=True).status == "wrote"
    paths = {lock.path: lock.holder_id for lock in store.list_file_locks(app.id)}
    assert paths["index.html"] == a.id
    assert paths["styles.css"] == designer.id


def test_threaded_claims_only_one_winner():
    _user, app, a, b = _setup()
    winners = []

    def grab(agent_id):
        try:
            claim_path(app.id, "app.js", agent_id, wait_seconds=0)
            winners.append(agent_id)
        except LockBusyError:
            pass

    threads = [
        threading.Thread(target=grab, args=(a.id,)),
        threading.Thread(target=grab, args=(b.id,)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(winners) == 1
