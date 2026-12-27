"""Restart, init, backup and restore, the operator's report and reset (A11, A18)."""
import pytest
import sqlite3
import gzip
import json
import os
import re
import shutil
from pathlib import Path

from conftest import JPG, PDF, Browser, text
from smriticare import create_app


def run(app, *args):
    result = app.test_cli_runner().invoke(args=list(args))
    return result


def with_data(app, now):
    owner = Browser(app).signup()
    person = owner.add_person("Zzperson")
    owner.upload(person, PDF)
    owner.add_medicine(person, "Zzmedicine")
    return owner, person


def test_restart_keeps_data_and_init_can_run_twice(make_app, now):
    app = make_app()
    owner, person = with_data(app, now)
    for _ in range(2):
        result = run(app, "init")
        assert result.exit_code == 0, result.output
    assert "OPERATOR_NAME" in result.output
    again = Browser(make_app())
    again.login("meera")
    assert "Zzperson" in again.page("/people")
    report = again.value("SELECT id FROM reports")
    assert again.get(f"/reports/{report}/file").data == PDF


def test_init_creates_private_directories_and_tidies(tmp_path, make_app, now):
    app = make_app()
    owner, person = with_data(app, now)
    data = Path(app.config["DATA_DIR"])
    for name in ("", "uploads", "tmp", "backups"):
        if name:
            assert (data / name).stat().st_mode & 0o077 == 0, name
    family = next((data / "uploads").iterdir())
    orphan, young, temp = family / "orphan.pdf", family / "young.pdf", data / "tmp" / "left"
    for path in (orphan, young, temp):
        path.write_bytes(b"x")
    for path in (orphan, temp, *family.glob("*.pdf")):
        if path != young:
            os.utime(path, (1, 1))
    gone = data / "uploads" / "999"
    gone.mkdir()
    now.advance(days=100)
    assert run(app, "init").exit_code == 0
    assert not orphan.exists() and not temp.exists() and young.exists() and not gone.exists()
    assert len(list(family.glob("*.pdf"))) == 2  # the recorded report and the young file
    for table in ("sessions", "attempts", "used_forms"):
        assert owner.value(f"SELECT COUNT(*) FROM {table}") == 0, table


def test_backup_then_restore_and_old_backups_pruned(make_app, now, tmp_path):
    import gzip
    app = make_app()
    owner, person = with_data(app, now)
    data = Path(app.config["DATA_DIR"])
    assert run(app, "backup").exit_code == 0
    first = next((data / "backups").iterdir())
    dump_file = first / "families.jsonl.gz"
    assert dump_file.exists()
    with gzip.open(dump_file, "rt", encoding="utf-8") as fh:
        raw = fh.read()
    lines = [line for line in raw.splitlines() if line.strip()]
    assert len(lines) >= 2
    assert "token_hash" not in raw and '"sessions"' not in raw
    linked = next((first / "uploads").rglob("*.pdf"))
    assert linked.read_bytes() == PDF and linked.stat().st_nlink == 2
    assert "smriticare-" in run(app, "backup").output  # a second in the same second gets its own folder
    assert len(list((data / "backups").iterdir())) == 2

    restored = tmp_path / "restored"
    restored.mkdir()
    shutil.copytree(first / "uploads", restored / "uploads")
    fresh = make_app(DATA_DIR=restored)
    assert run(fresh, "restore", str(first)).exit_code == 0
    assert run(fresh, "restore", str(first)).exit_code != 0  # refused when families exist
    assert run(fresh, "init").exit_code == 0
    browser = Browser(fresh)
    browser.login("meera")
    report = browser.value("SELECT id FROM reports")
    assert browser.get(f"/reports/{report}/file").data == PDF

    now.advance(days=8, seconds=10)
    assert run(app, "backup").exit_code == 0
    assert len(list((data / "backups").iterdir())) == 1


@pytest.mark.parametrize("with_family", [True, False])
def test_an_upgrade_copies_the_database_first_and_stops_on_bad_sql(make_app, now, tmp_path, monkeypatch, with_family):
    from smriticare import db
    app = make_app()
    if with_family:
        Browser(app).signup()
    migrations = tmp_path / "migrations"
    shutil.copytree(db.MIGRATIONS, migrations)
    monkeypatch.setattr(db, "MIGRATIONS", migrations)
    monkeypatch.setattr(db, "_cached_template", None)
    mdb = db.mongo(app.config)
    start = db.version(mdb)
    (migrations / f"{start + 1:03d}_more.sql").write_text(
        f"BEGIN; CREATE TABLE more (x); PRAGMA user_version = {start + 1}; COMMIT;")
    db.migrate(app.config)
    assert db.version(mdb) == start + 1
    backups = list((Path(app.config["DATA_DIR"]) / "backups").glob("before-migration-*.jsonl.gz"))
    assert len(backups) == (1 if with_family else 0)
    if with_family:
        assert json.loads(gzip.open(backups[0], "rt").readline()) == {"schema": start}
    before = list(mdb.families.find())
    assert all(doc["schema"] == start + 1 and doc["tables"]["more"] == [] for doc in before)
    (migrations / f"{start + 2:03d}_bad.sql").write_text("BEGIN; CREATE TABLE half (x); nonsense; COMMIT;")
    with pytest.raises(sqlite3.OperationalError):
        db.migrate(app.config)
    assert db.version(mdb) == start + 1 and list(mdb.families.find()) == before


def test_reset_owner(make_app, now):
    app = make_app()
    owner = Browser(app).signup()
    member = Browser(app)
    member.join(owner.invite(), "rohan")
    old_code = owner.recovery_code
    for login in ("rohan", "nobody"):
        result = run(app, "reset-owner", login)
        assert result.exit_code != 0 and "owner" in result.output
    result = run(app, "reset-owner", "Meera")
    assert result.exit_code == 0, result.output
    temporary = re.search(r"Temporary password: (\S+)", result.output)[1]
    code = re.search(r"New recovery code:\s+(\S+)", result.output)[1]
    assert code != old_code
    assert owner.get("/people").status_code == 303
    assert member.get("/people").status_code == 200
    fresh = Browser(app)
    fresh.login("meera", temporary)
    assert fresh.get("/").headers["Location"] == "/account/password"
    stale = Browser(app).post("/recover", {"login_name": "meera", "code": old_code, "password": "another password"})
    assert stale.status_code == 400


def brief(browser, now, person, offset=1, doctor="Dr A"):
    visit = browser.add_visit(person, now.day(offset), doctor=doctor)
    browser.page(f"/visits/{visit}/brief")
    return visit


def test_report_counts_per_channel_and_nothing_else(make_app, now):
    app = make_app(SIGNUP_CODES="CARD-1:clinic,CARD-2:pharmacy")
    started = now.at

    early = Browser(app).signup("zzlogin1", "Zzfamily", code="CARD-1")
    person = early.add_person("Zzperson", allergies="Zzallergy")
    early.add_medicine(person, "Zzmedicine")
    early.page("/sample")
    visit = brief(early, now, person, 0)
    early.page(f"/visits/{visit}/brief")  # the same visit again is not a second visit
    early.wrap(visit, "medicines", {"changed_any": "no"})
    Browser(app).join(early.invite(), "zzlogin2")

    late = Browser(app).signup("zzlogin3", "Zzfamily2", code="CARD-2")
    other = late.add_person()
    brief(late, now, other, 0)

    now.at = started + 90 * 86400
    early = Browser(app)
    assert early.login("zzlogin1").status_code == 303
    brief(early, now, person)
    now.at = started + 91 * 86400
    late = Browser(app)
    assert late.login("zzlogin3").status_code == 303
    brief(late, now, other)

    result = run(app, "report")
    assert result.exit_code == 0, result.output
    lines = [line.split() for line in result.output.splitlines()]
    assert lines[1] == ["clinic", "1", "1", "1", "1", "1"]
    assert lines[2] == ["pharmacy", "1", "1", "0", "0", "0"]
    assert "Zz" not in result.output and "zz" not in result.output
    assert "Deleted families are not counted." in result.output
    before = run(app, "report", "--signed-up-before", "2027-01-04").output
    assert "clinic" not in before
    assert "clinic" in run(app, "report", "--signed-up-before", "2027-01-05").output
