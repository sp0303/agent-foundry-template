"""Reading a prescription photo (PRD Stage 2). The made-up adapter and loopback sockets only."""
import shutil
import sqlite3

import pytest

from conftest import Browser
from smriticare import db
from smriticare.store import FamilyStore

NOTICE = {"company": "A company", "country": "A country", "retention": "30 days", "version": "1"}


@pytest.fixture
def store(owner, app, now):
    conn = db.connect(app.config["DATA_DIR"])
    yield FamilyStore(conn, owner.value("SELECT id FROM families"), 2000)
    conn.close()


def a_report(owner):
    owner.upload(owner.add_person(), kind="prescription")
    return owner.value("SELECT MAX(id) FROM reports")


def test_migration_from_filled_version_1_and_2(tmp_path, monkeypatch):
    for upto in (1, 2):
        folder = tmp_path / f"m{upto}"
        folder.mkdir()
        for number, path in db.migration_files()[:upto]:
            shutil.copy(path, folder / path.name)
        data = str(tmp_path / f"d{upto}")
        with monkeypatch.context() as patch:
            patch.setattr(db, "MIGRATIONS", folder)
            db.migrate(data)
        conn = db.connect(data)
        conn.execute("INSERT INTO families (name, channel, created_at) VALUES ('F', 'none', 1)")
        conn.close()
        db.migrate(data)
        assert db.schema_version(data) == 3
        conn = db.connect(data)
        assert conn.execute("SELECT name FROM families").fetchone()[0] == "F"
        conn.execute("SELECT * FROM slip_reads")
        conn.close()


def test_consent_is_only_for_the_facts_it_named(owner, store):
    with store.tx():
        store.turn_ai_on(NOTICE, "Meera")
        store.turn_ai_on(NOTICE, "Meera")
    assert store.opted_in(NOTICE)
    for key in NOTICE:
        assert not store.opted_in({**NOTICE, key: "other"}), key
    report = a_report(owner)
    assert store.reserve_read(report, NOTICE, 5, 10)[0] == "run"
    with store.tx():
        store.turn_ai_on({**NOTICE, "company": "Another"}, "Meera")
    assert owner.value("SELECT COUNT(*) FROM slip_reads") == 0
    assert owner.value("SELECT COUNT(*) FROM ai_consents WHERE withdrawn_at IS NULL") == 1


def test_reserve_finish_release_and_limits(owner, store, now):
    report = a_report(owner)
    assert store.reserve_read(report, NOTICE, 5, 10) == ("off",)
    with store.tx():
        store.turn_ai_on(NOTICE, "Meera")
    _, read, day, month = store.reserve_read(report, NOTICE, 2, 10)
    assert store.reserve_read(report, NOTICE, 2, 10) == ("exists",)
    store.release_read(read, (day, month))  # nothing was sent
    assert owner.value("SELECT reads FROM ai_family_days") == 0
    assert owner.value("SELECT reads FROM ai_months") == 0

    _, first, _, _ = store.reserve_read(report, NOTICE, 2, 10)
    now.advance(seconds=91)  # that request died
    _, second, _, _ = store.reserve_read(report, NOTICE, 2, 10)
    assert second > first
    assert not store.finish_read(first, "{}")
    assert store.finish_read(second, "{}") and store.reserve_read(report, NOTICE, 9, 10) == ("exists",)
    store.discard_draft(report)
    assert store.reserve_read(report, NOTICE, 2, 10) == ("family_limit",)
    assert store.reserve_read(report, NOTICE, 9, 2) == ("month_limit",)
    now.advance(days=1)
    assert store.reserve_read(report, NOTICE, 2, 10)[0] == "run"


def test_a_draft_lasts_seven_days(owner, store, now):
    report = a_report(owner)
    with store.tx():
        store.turn_ai_on(NOTICE, "Meera")
    _, read, _, _ = store.reserve_read(report, NOTICE, 5, 10)
    store.finish_read(read, "{}")
    now.advance(days=7, seconds=-1)
    assert store.slip_read(report)
    now.advance(seconds=1)
    assert store.slip_read(report) is None
    with store.tx():
        assert not store.take_draft(report, read)
    assert store.reserve_read(report, NOTICE, 5, 10)[0] == "run"
