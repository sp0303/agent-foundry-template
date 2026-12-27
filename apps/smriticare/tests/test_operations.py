"""Restart, init, backup and restore, migrations and the operator's report (A11, A18)."""
import pytest
import sqlite3
import gzip
import json
import os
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


@pytest.mark.parametrize("old_ver", [1, 2, 3, 4])
def test_filled_old_database_upgrades_to_latest_with_rows(make_app, now, old_ver):
    from smriticare import db
    available = {num for num, _file in db.migrations()}
    if old_ver not in available:
        pytest.skip(f"migration {old_ver} not present")
    app = make_app()
    mdb = db.mongo(app.config)
    latest = db.latest_version()
    blob, triggers, tables = db._build_template(max_version=old_ver)
    conn = sqlite3.connect(":memory:", isolation_level=None)
    try:
        conn.row_factory = sqlite3.Row
        conn.deserialize(blob)
        conn.execute("PRAGMA foreign_keys=ON")
        for sql in triggers:
            conn.execute(sql)
        fid = 1
        ts = now.at
        conn.execute(
            "INSERT INTO families (id, name, channel, created_at) VALUES (?,?,?,?)",
            (fid, "Kulkarni", "clinic", ts),
        )
        user_cols = set(tables["users"])
        if "login_name" in user_cols:
            conn.execute(
                "INSERT INTO users (id, family_id, login_name, display_name, password_hash, role, "
                "recovery_hash, must_change_password, consent_version, consented_at, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (1000001, fid, "meera", "Meera", "old-hash", "owner", "old-rec", 0, "2026-12", ts, ts),
            )
        else:
            conn.execute(
                "INSERT INTO users (id, family_id, google_sub, display_name, email, role, "
                "consent_version, consented_at, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (1000001, fid, "meera", "Meera", "meera@example.test", "owner", "2026-12", ts, ts),
            )
        conn.execute(
            "INSERT INTO persons (id, family_id, name, consent_basis, consent_by, consent_version, "
            "consent_at, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (1000001, fid, "Savitri", "patient_agreed", "Meera", "2026-12", ts, ts),
        )
        conn.execute(
            "INSERT INTO medicines (id, family_id, person_id, name, strength, pattern, units_milli, "
            "start_date, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (1000001, fid, 1000001, "Metformin", "500 mg", "1-0-1", 2000, now.day(-10), "current", ts),
        )
        conn.execute(
            "INSERT INTO medicine_events (id, family_id, medicine_id, kind, event_date, name, strength, "
            "pattern, units_milli, start_date, source, recorded_by, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (1000001, fid, 1000001, "started", now.day(-10), "Metformin", "500 mg", "1-0-1", 2000,
             now.day(-10), "typed", "Meera", ts),
        )
        conn.execute(
            "INSERT INTO doctors (id, family_id, name, name_key, created_at) VALUES (?,?,?,?,?)",
            (1000001, fid, "Dr Sudha Menon", "sudha menon", ts),
        )
        conn.execute(
            "INSERT INTO visits (id, family_id, person_id, doctor_id, visit_date, status, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (1000001, fid, 1000001, 1000001, now.day(2), "planned", ts),
        )
        conn.execute(
            "INSERT INTO questions (id, family_id, person_id, text, asked_by, created_at) VALUES (?,?,?,?,?,?)",
            (1000001, fid, 1000001, "Why are feet swelling?", "Meera", ts),
        )
        conn.execute(
            "INSERT INTO follow_ups (id, family_id, person_id, task, owner_name, due_date, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (1000001, fid, 1000001, "Book eye check", "Meera", now.day(5), ts),
        )
        if "sessions" in tables:
            conn.execute(
                "INSERT INTO sessions (token_hash, user_id, csrf_token, created_at, last_seen_at) "
                "VALUES (?,?,?,?,?)",
                ("tok-hash", 1000001, "csrf-tok", ts, ts),
            )
        doc = db._dump(conn, fid, rev=1, schema_version=old_ver, tables=tables)
    finally:
        conn.close()

    mdb["families"].drop_indexes()
    mdb["families"].insert_one(doc)
    mdb["meta"].replace_one({"_id": "schema"}, {"_id": "schema", "version": old_ver}, upsert=True)
    mdb["meta"].replace_one({"_id": "family_id"}, {"_id": "family_id", "value": 1}, upsert=True)

    db.migrate(app.config)
    assert db.version(mdb) == latest
    upgraded = mdb["families"].find_one({"_id": fid})
    assert upgraded["schema"] == latest
    user = upgraded["tables"]["users"][0]
    assert user["google_sub"] == "meera"
    assert user["display_name"] == "Meera"
    assert user["role"] == "owner"
    assert "login_name" not in user and "password_hash" not in user and "recovery_hash" not in user
    assert [r["name"] for r in upgraded["tables"]["persons"]] == ["Savitri"]
    assert [r["name"] for r in upgraded["tables"]["medicines"]] == ["Metformin"]
    assert len(upgraded["tables"]["medicine_events"]) == 1
    assert [r["name"] for r in upgraded["tables"]["doctors"]] == ["Dr Sudha Menon"]
    assert [r["visit_date"] for r in upgraded["tables"]["visits"]] == [now.day(2)]
    assert [r["text"] for r in upgraded["tables"]["questions"]] == ["Why are feet swelling?"]
    assert [r["task"] for r in upgraded["tables"]["follow_ups"]] == ["Book eye check"]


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


def test_cleanup_removes_old_helper_and_admin_log_rows(make_app, now):
    from smriticare import cli, db

    app = make_app()
    mdb = db.mongo(app.config)
    ts = now.at
    day = 86400

    mdb["chats"].insert_many([
        {"_id": "old-chat", "updated_at": ts - day},
        {"_id": "new-chat", "updated_at": ts - day + 60},
    ])
    mdb["helper_cards"].insert_many([
        {"_id": "old-card", "created_at": ts - day},
        {"_id": "new-card", "created_at": ts - day + 60},
    ])
    mdb["helper_photos"].insert_many([
        {"_id": "old-photo", "created_at": ts - day},
        {"_id": "new-photo", "created_at": ts - day + 60},
    ])
    mdb["ai_grants"].insert_many([
        {"_id": "old-grant", "started_at": ts - 40 * day},
        {"_id": "new-grant", "started_at": ts - 40 * day + 60},
    ])
    mdb["admin_log"].insert_many([
        {"_id": "old-log", "at": ts - 365 * day},
        {"_id": "new-log", "at": ts - 365 * day + 60},
    ])

    cli.clean_up(app.config, app.config["BACKUP_DAYS"])

    assert [d["_id"] for d in mdb["chats"].find()] == ["new-chat"]
    assert [d["_id"] for d in mdb["helper_cards"].find()] == ["new-card"]
    assert [d["_id"] for d in mdb["helper_photos"].find()] == ["new-photo"]
    assert [d["_id"] for d in mdb["ai_grants"].find()] == ["new-grant"]
    assert [d["_id"] for d in mdb["admin_log"].find()] == ["new-log"]


def test_privacy_page_states_required_facts(anon):
    body = text(anon.get("/privacy")).lower()
    assert "assistant is optional" in body
    assert "google's gemini service" in body
    assert "chats are deleted after 24 hours" in body
    assert "each entry and every change" in body
    assert "open a family's file to help" in body
    assert "name, verified email address and an account number" in body
