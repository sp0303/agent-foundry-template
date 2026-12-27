"""MongoDB storage, leases, concurrency, isolation, throttle, backup and restore."""
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from werkzeug.exceptions import TooManyRequests

from app import auth, cli, clock, create_app, db
from conftest import FAST_HASH, TEST_MONGO_URL, Owner, approve_extra, dump


def _insert_client(conn, wid, name):
    conn.execute(
        "INSERT INTO clients(workspace_id, name, contact, created_at) VALUES (?,?,?,?)",
        (wid, name, "Contact", clock.now()),
    )


def test_two_parallel_writes_both_survive(app, owner):
    mdb = db.mongo(app.config)
    wid = owner.id
    start_rev = mdb.workspaces.find_one({"_id": wid})["rev"]
    barrier = threading.Barrier(2)
    errors = []

    def writer(name):
        try:
            barrier.wait(5)
            with db.tx(wid, mdb) as conn:
                _insert_client(conn, wid, name)
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(n,)) for n in ("Alpha", "Beta")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)

    assert errors == []
    doc = mdb.workspaces.find_one({"_id": wid})
    names = {row["name"] for row in doc["tables"]["clients"]}
    assert {"Alpha", "Beta"} <= names
    assert doc["rev"] == start_rev + 2


def test_save_with_changed_rev_is_refused_and_changes_nothing(app, owner):
    mdb = db.mongo(app.config)
    wid = owner.id
    before = dump(app, wid)

    with pytest.raises(db.Busy):
        with db.tx(wid, mdb) as conn:
            _insert_client(conn, wid, "Ghost")
            mdb.workspaces.update_one({"_id": wid}, {"$inc": {"rev": 1}})

    assert dump(app, wid) == before
    doc = mdb.workspaces.find_one({"_id": wid})
    assert all(row["name"] != "Ghost" for row in doc["tables"]["clients"])


def test_expired_lease_can_be_taken_and_late_writer_is_refused(app, owner):
    mdb = db.mongo(app.config)
    wid = owner.id
    past = datetime.now(timezone.utc) - timedelta(seconds=60)

    with pytest.raises(db.Busy):
        with db.tx(wid, mdb) as slow:
            _insert_client(slow, wid, "LateWriter")
            # Simulate writer 1 stalling past its 15s lease.
            mdb.workspaces.update_one({"_id": wid}, {"$set": {"lease.until": past}})
            with db.tx(wid, mdb) as fast:
                _insert_client(fast, wid, "Winner")

    doc = mdb.workspaces.find_one({"_id": wid})
    names = {row["name"] for row in doc["tables"]["clients"]}
    assert "Winner" in names
    assert "LateWriter" not in names


def test_exception_in_tx_saves_nothing_and_frees_lease(app, owner):
    mdb = db.mongo(app.config)
    wid = owner.id
    before = dump(app, wid)

    with pytest.raises(RuntimeError, match="boom"):
        with db.tx(wid, mdb) as conn:
            _insert_client(conn, wid, "RolledBack")
            raise RuntimeError("boom")

    assert dump(app, wid) == before
    doc = mdb.workspaces.find_one({"_id": wid})
    assert "lease" not in doc or doc["lease"] is None
    with db.hold(wid, mdb):
        pass


def test_write_outside_tx_fails(app, owner):
    mdb = db.mongo(app.config)
    mem = db.load(owner.id, mdb)
    assert mem is not None
    with pytest.raises(sqlite3.OperationalError):
        mem.conn.execute(
            "UPDATE workspaces SET business_name='nope' WHERE id=?",
            (owner.id,),
        )


def test_ids_from_two_workspaces_never_collide(app):
    a = Owner(app, "aaa", "A Studio")
    b = Owner(app, "bbb", "B Studio")

    def populate(o, tag):
        cid = o.client(name=f"{tag}-client")
        pid = o.project(title=f"{tag}-project", client_id=cid)
        iid = approve_extra(o, pid, title=f"{tag}-extra")
        o.ok(o.post(f"/items/{iid}/billed"))
        waiting = o.extra(pid, title=f"{tag}-waiting")
        from conftest import visit
        visit(o, waiting).ask(f"{tag}-q")
        qid = o.one("SELECT id FROM questions WHERE workspace_id=?", o.id)
        bid = o.one("SELECT id FROM billings WHERE workspace_id=?", o.id)
        return {"client": cid, "project": pid, "item": {iid, waiting}, "question": qid, "billing": bid}

    ids_a = populate(a, "A")
    ids_b = populate(b, "B")
    assert ids_a["client"] != ids_b["client"]
    assert ids_a["project"] != ids_b["project"]
    assert ids_a["item"].isdisjoint(ids_b["item"])
    assert ids_a["question"] != ids_b["question"]
    assert ids_a["billing"] != ids_b["billing"]


def test_deleted_id_is_not_reused_after_reload(app, owner):
    project = owner.project()
    first = owner.extra(project, title="First", do="draft")
    owner.ok(owner.post(f"/items/{first}/delete"))
    # Reload fresh from MongoDB to verify sqlite_sequence persisted.
    mdb = db.mongo(app.config)
    mem = db.load(owner.id, mdb)
    assert mem is not None
    second = owner.extra(project, title="Second", do="draft")
    assert second > first


def test_throttle_is_exact_under_20_parallel_tries(app):
    mdb = db.mongo(app.config)
    key = f"parallel-{uuid.uuid4().hex}"
    limit = 10
    barrier = threading.Barrier(20)
    results = []
    lock = threading.Lock()

    def attempt():
        with app.app_context():
            barrier.wait(5)
            try:
                auth.throttle([(key, limit, 3600)])
                outcome = "ok"
            except TooManyRequests:
                outcome = "429"
            with lock:
                results.append(outcome)

    threads = [threading.Thread(target=attempt) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)

    assert results.count("ok") == limit
    assert results.count("429") == 20 - limit
    doc = mdb.throttle.find_one({"_id": key})
    assert doc is not None and len(doc["hits"]) == limit


def test_deleted_workspace_leaves_no_document_session_or_device(app, owner):
    mdb = db.mongo(app.config)
    wid = owner.id
    assert mdb.workspaces.find_one({"_id": wid}) is not None
    assert mdb.sessions.count_documents({"workspace_id": wid}) >= 1
    assert mdb.devices.count_documents({"workspace_id": wid}) >= 1

    response = owner.post(
        "/settings/delete",
        {"business_name": owner.business, "password": owner.password},
    )
    assert response.location == "/goodbye"
    assert mdb.workspaces.find_one({"_id": wid}) is None
    assert mdb.sessions.count_documents({"workspace_id": wid}) == 0
    assert mdb.devices.count_documents({"workspace_id": wid}) == 0


def test_backup_then_restore_and_refuse_non_empty(app, owner, tmp_path, mongo_client):
    project = owner.project()
    approve_extra(owner, project, title="Approved one")
    owner.noted(project, title="Noted one")
    before = dump(app, owner.id)

    backup = Path(cli.backup_now(app.config))
    assert backup.exists()

    restored_dir = tmp_path / "mongo_restore"
    restored_dir.mkdir()
    (restored_dir / "link.key").write_bytes((Path(app.config["DATA_DIR"]) / "link.key").read_bytes())
    target_db = f"vd_t_restore_{uuid.uuid4().hex[:12]}"
    try:
        second = create_app({
            "DATA_DIR": str(restored_dir),
            "MONGO_URL": TEST_MONGO_URL,
            "MONGO_DB": target_db,
            "PASSWORD_HASH_METHOD": FAST_HASH,
        })
        res = second.test_cli_runner().invoke(args=["restore", str(backup)])
        assert res.exit_code == 0, res.output
        assert dump(second, owner.id) == before

        again = second.test_cli_runner().invoke(args=["restore", str(backup)])
        assert again.exit_code != 0
    finally:
        mongo_client.drop_database(target_db)
