"""MongoDB storage, leases, concurrency, isolation, throttle, ai_months, backup and restore."""
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from werkzeug.exceptions import TooManyRequests

from conftest import PASSWORD, TEST_MONGO_URL, Browser, whole
from smriticare import auth, clock, create_app, db
from smriticare.store import FamilyStore

NOTICE = {"company": "A company", "country": "A country", "retention": "30 days", "version": "1"}


def _family_id(browser, login="meera"):
    return browser.value("SELECT family_id FROM users WHERE login_name=?", login)


def _dump(app, family_id):
    with whole(app) as conn:
        tables = (
            "users", "persons", "doctors", "visits", "medicines", "medicine_events",
            "reports", "visit_reports", "questions", "follow_ups", "invites",
            "ai_consents", "ai_family_days", "slip_reads", "used_forms",
        )
        data = {
            t: [tuple(r) for r in conn.execute(
                f"SELECT * FROM {t} WHERE family_id=? ORDER BY 1", (family_id,)
            )]
            for t in tables
        }
        data["families"] = [tuple(r) for r in conn.execute(
            "SELECT * FROM families WHERE id=?", (family_id,)
        )]
        return data


def _insert_person(conn, fid, name):
    conn.execute(
        "INSERT INTO persons (family_id, name, consent_basis, consent_by, consent_version, consent_at, created_at) "
        "VALUES (?,?, 'patient_agreed', 'Meera', '1', ?, ?)",
        (fid, name, clock.now(), clock.now()),
    )


def test_two_parallel_writes_both_survive(app, owner):
    mdb = db.mongo(app.config)
    fid = _family_id(owner)
    start_rev = mdb.families.find_one({"_id": fid})["rev"]
    barrier = threading.Barrier(2)
    errors = []

    def writer(name):
        try:
            barrier.wait(5)
            with db.tx(fid, mdb) as conn:
                _insert_person(conn, fid, name)
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(n,)) for n in ("Alpha", "Beta")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)

    assert errors == []
    doc = mdb.families.find_one({"_id": fid})
    names = {row["name"] for row in doc["tables"]["persons"]}
    assert {"Alpha", "Beta"} <= names
    assert doc["rev"] == start_rev + 2


def test_save_with_changed_rev_is_refused_and_changes_nothing(app, owner):
    mdb = db.mongo(app.config)
    fid = _family_id(owner)
    before = _dump(app, fid)

    with pytest.raises(db.Busy):
        with db.tx(fid, mdb) as conn:
            _insert_person(conn, fid, "Ghost")
            mdb.families.update_one({"_id": fid}, {"$inc": {"rev": 1}})

    assert _dump(app, fid) == before
    doc = mdb.families.find_one({"_id": fid})
    assert all(row["name"] != "Ghost" for row in doc["tables"]["persons"])


def test_expired_lease_can_be_taken_and_late_writer_is_refused(app, owner):
    mdb = db.mongo(app.config)
    fid = _family_id(owner)
    past = datetime.now(timezone.utc) - timedelta(seconds=60)

    with pytest.raises(db.Busy):
        with db.tx(fid, mdb) as slow:
            _insert_person(slow, fid, "LateWriter")
            # Simulate writer 1 stalling past its lease.
            mdb.families.update_one({"_id": fid}, {"$set": {"lease.until": past}})
            with db.tx(fid, mdb) as fast:
                _insert_person(fast, fid, "Winner")

    doc = mdb.families.find_one({"_id": fid})
    names = {row["name"] for row in doc["tables"]["persons"]}
    assert "Winner" in names
    assert "LateWriter" not in names


def test_exception_in_tx_saves_nothing_and_frees_lease(app, owner):
    mdb = db.mongo(app.config)
    fid = _family_id(owner)
    before = _dump(app, fid)

    with pytest.raises(RuntimeError, match="boom"):
        with db.tx(fid, mdb) as conn:
            _insert_person(conn, fid, "RolledBack")
            raise RuntimeError("boom")

    assert _dump(app, fid) == before
    doc = mdb.families.find_one({"_id": fid})
    assert "lease" not in doc or doc["lease"] is None
    with db.hold(fid, mdb):
        pass


def test_write_outside_tx_fails(app, owner):
    mdb = db.mongo(app.config)
    fid = _family_id(owner)
    mem = db.load(fid, mdb)
    assert mem is not None
    with pytest.raises(sqlite3.OperationalError):
        mem.conn.execute("UPDATE families SET name='nope' WHERE id=?", (fid,))


def test_ids_from_two_families_never_collide(app, now):
    a = Browser(app).signup("aaa", "A Family")
    b = Browser(app).signup("bbb", "B Family")
    fid_a, fid_b = _family_id(a, "aaa"), _family_id(b, "bbb")

    def populate(o, fid, tag):
        pid = o.add_person(f"{tag}person")
        mid = o.add_medicine(pid, f"{tag}med", morning="1")
        vid = o.add_visit(pid, now.day(), doctor=f"Dr {tag}")
        qid = o.add_question(pid, f"{tag}question")
        fuid = o.add_follow_up(pid, f"{tag}task", now.day())
        did = o.value("SELECT MAX(id) FROM doctors WHERE family_id=?", fid)
        for rid in (pid, mid, vid, qid, fuid, did):
            assert rid >= fid * 1_000_000
        return {"person": pid, "medicine": mid, "visit": vid, "question": qid, "follow_up": fuid, "doctor": did}

    ids_a = populate(a, fid_a, "A")
    ids_b = populate(b, fid_b, "B")
    for key in ids_a:
        assert ids_a[key] != ids_b[key], key


def test_deleted_id_is_not_reused_after_reload(app, owner, now):
    person = owner.add_person()
    first = owner.add_visit(person, now.day())
    owner.ok(f"/visits/{first}/delete")
    # Reload fresh from MongoDB to verify sqlite_sequence persisted.
    mdb = db.mongo(app.config)
    mem = db.load(_family_id(owner), mdb)
    assert mem is not None
    second = owner.add_visit(person, now.day())
    assert second > first


def test_throttle_is_exact_under_20_parallel_tries(app):
    mdb = db.mongo(app.config)
    key = f"parallel-{uuid.uuid4().hex}"
    limit = auth.LIMITS["signup"][0]
    barrier = threading.Barrier(20)
    results = []
    lock = threading.Lock()

    def attempt():
        with app.app_context():
            barrier.wait(5)
            try:
                auth.throttle(("signup", key))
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
    doc = mdb.throttle.find_one({"_id": auth.digest(f"signup:{key}")})
    assert doc is not None and len(doc["hits"]) == 20  # refused tries count too, as before


def test_deleted_family_leaves_no_document_or_session(app, owner):
    mdb = db.mongo(app.config)
    fid = _family_id(owner)
    assert mdb.families.find_one({"_id": fid}) is not None
    assert mdb.sessions.count_documents({"family_id": fid}) >= 1

    response = owner.ok("/family/delete", {"family_name": "Kulkarni", "password": PASSWORD})
    assert response.headers["Location"] == "/goodbye"
    assert mdb.families.find_one({"_id": fid}) is None
    assert mdb.sessions.count_documents({"family_id": fid}) == 0


def test_backup_then_restore_and_refuse_non_empty(app, owner, tmp_path, mongo_client):
    person = owner.add_person("BackedUp")
    owner.upload(person)
    fid = _family_id(owner)
    before = _dump(app, fid)

    result = app.test_cli_runner().invoke(args=["backup"])
    assert result.exit_code == 0, result.output
    backup = next((Path(app.config["DATA_DIR"]) / "backups").iterdir())
    assert (backup / "families.jsonl.gz").exists()

    restored_dir = tmp_path / "mongo_restore"
    restored_dir.mkdir()
    target_db = f"sc_t_restore_{uuid.uuid4().hex[:12]}"
    try:
        cfg = {
            "DATA_DIR": str(restored_dir),
            "MONGO_URL": TEST_MONGO_URL,
            "MONGO_DB": target_db,
            "PASSWORD_METHOD": "pbkdf2:sha256:1",
            "MIN_FREE_MB": 0,
        }
        db.migrate(cfg)
        second = create_app(cfg)
        res = second.test_cli_runner().invoke(args=["restore", str(backup)])
        assert res.exit_code == 0, res.output
        assert _dump(second, fid) == before

        again = second.test_cli_runner().invoke(args=["restore", str(backup)])
        assert again.exit_code != 0
    finally:
        mongo_client.drop_database(target_db)


def test_month_limit_exact_under_20_parallel_tries_and_refunds(app, owner, now):
    mdb = db.mongo(app.config)
    fid = _family_id(owner)
    month = clock.today().strftime("%Y-%m")
    limit = 7
    with app.app_context():
        conn = db.open(fid)
        try:
            st = FamilyStore(fid, 2000)
            with st.tx():
                st.turn_ai_on(NOTICE, "Meera")
        finally:
            db.close()

    person = owner.add_person()
    reports = [owner.upload_slip(person) for _ in range(20)]
    barrier = threading.Barrier(20)
    results = []
    lock = threading.Lock()

    def try_read(report_id):
        with app.app_context():
            conn = db.open(fid)
            try:
                st = FamilyStore(fid, 2000)
                barrier.wait(5)
                try:
                    res = st.reserve_read(report_id, NOTICE, 100, limit)
                except db.Busy:
                    res = ("busy",)
                with lock:
                    results.append(res)
            finally:
                db.close()

    threads = [threading.Thread(target=try_read, args=(r,)) for r in reports]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)

    ran = [r for r in results if r[0] == "run"]
    assert len(ran) == limit
    assert mdb.ai_months.find_one({"_id": month})["reads"] == limit
    assert all(r[0] in ("run", "month_limit") for r in results)

    # Releasing a read refunds both the family day count and the month count.
    _, read_id, day, read_month = ran[0]
    with app.app_context():
        conn = db.open(fid)
        try:
            st = FamilyStore(fid, 2000)
            st.release_read(read_id, (day, read_month))
        finally:
            db.close()
    assert mdb.ai_months.find_one({"_id": month})["reads"] == limit - 1
    assert owner.value("SELECT reads FROM ai_family_days WHERE family_id=? AND day=?", fid, day) == limit - 1

    # Releasing repeatedly never drops the month below zero.
    with app.app_context():
        conn = db.open(fid)
        try:
            st = FamilyStore(fid, 2000)
            for _ in range(limit + 3):
                st.release_read(read_id, (day, read_month))
        finally:
            db.close()
    assert mdb.ai_months.find_one({"_id": month})["reads"] >= 0

    # A failed save during reserve_read refunds the month count.
    mdb.ai_months.replace_one({"_id": month}, {"_id": month, "reads": 0}, upsert=True)
    extra_report = owner.upload_slip(owner.add_person("FailSave"))
    from pymongo.collection import Collection
    orig_replace = Collection.replace_one
    bumped = []

    def bump_rev_before_save(self, filt, *args, **kwargs):
        if self.name == "families":
            bumped.append(mdb.ai_months.find_one({"_id": month})["reads"])
            mdb.families.update_one({"_id": fid}, {"$inc": {"rev": 1}})
        return orig_replace(self, filt, *args, **kwargs)

    with app.app_context():
        conn = db.open(fid)
        try:
            st = FamilyStore(fid, 2000)
            from unittest.mock import patch
            with patch.object(Collection, "replace_one", bump_rev_before_save):
                with pytest.raises(db.Busy):
                    st.reserve_read(extra_report, NOTICE, 100, limit)
        finally:
            db.close()
    assert bumped == [1]  # it was counted, the save failed, and the count was given back
    assert mdb.ai_months.find_one({"_id": month})["reads"] == 0


def test_two_families_cannot_take_one_login_name_including_parallel_invites(app):
    a = Browser(app).signup("first", "Family A")
    b = Browser(app).signup("second", "Family B")

    # Direct create_family with an existing login name returns None.
    with app.app_context():
        created = db.create_family(
            {"name": "Dup", "channel": "none", "created_at": clock.now()},
            {"login_name": "first", "display_name": "Dup", "password_hash": "h",
             "role": "owner", "recovery_hash": "r", "consent_version": "1",
             "consented_at": clock.now(), "created_at": clock.now()},
        )
    assert created is None

    # Joining two families by invite at the same moment with the same login name.
    token_a = a.invite()
    token_b = b.invite()
    barrier = threading.Barrier(2)
    statuses = []
    lock = threading.Lock()

    def joiner(token):
        browser = Browser(app)
        # Obtain anon CSRF cookie before the barrier.
        browser.csrf()
        barrier.wait(5)
        resp = browser.join(token, "sharedname")
        with lock:
            statuses.append(resp.status_code)

    threads = [threading.Thread(target=joiner, args=(t,)) for t in (token_a, token_b)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)

    assert sorted(statuses) == [303, 400]
    with whole(app) as conn:
        count = conn.execute("SELECT COUNT(*) FROM users WHERE login_name='sharedname'").fetchone()[0]
    assert count == 1


def test_several_families_without_invites_can_exist(app):
    mdb = db.mongo(app.config)
    for idx in range(3):
        Browser(app).signup(f"noinvite{idx}", f"Family {idx}")
    docs = list(mdb.families.find({}))
    assert len(docs) == 3
    for doc in docs:
        assert doc["tables"].get("invites", []) == []
