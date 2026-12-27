"""K13 and the operator's commands."""
import gzip
import os
import time
import uuid
from pathlib import Path

import pytest
from bson import json_util

from app import cli, create_app, db, links
from conftest import TEST_MONGO_URL, Owner, Visitor, approve_extra, dump, visit, whole


def reopen(app):
    fresh = create_app({
        "DATA_DIR": app.config["DATA_DIR"],
        "MONGO_URL": app.config["MONGO_URL"],
        "MONGO_DB": app.config["MONGO_DB"],
    })
    fresh.testing = True
    return fresh


def test_restart_keeps_everything(app, owner):
    item = approve_extra(owner, owner.project())
    link = owner.link(item)
    before = dump(app, owner.id)
    again = reopen(app)
    assert dump(again, owner.id) == before
    assert "Already confirmed" in Visitor(again, link).text()


def test_init_twice_and_file_modes(app, owner):
    data = Path(app.config["DATA_DIR"])
    key = (data / "link.key").read_bytes()
    result = app.test_cli_runner().invoke(args=["init"])
    assert result.exit_code == 0 and "ready" in result.output
    assert (data / "link.key").read_bytes() == key and len(key) == 32
    assert (data / "link.key").stat().st_mode & 0o777 == 0o600
    assert data.stat().st_mode & 0o077 == 0
    assert app.test_client().get("/healthz").get_json() == {"status": "ok"}
    assert app.test_client().get("/").status_code == 303


def test_init_warns_about_operator(make_app, tmp_path):
    app = make_app("x", OPERATOR_NAME="", OPERATOR_CONTACT="")
    assert any("OPERATOR" in w for w in cli.initialise(app.config))


def test_privacy_shows_operator(app):
    html = app.test_client().get("/privacy").get_data(as_text=True)
    assert "op@example.com" in html and "cannot be edited in the app" in html
    lower = html.lower()
    assert "optional" in lower
    assert "gemini" in lower
    assert "24 hours" in lower
    assert "operator" in lower and "logged" in lower
    assert "google sign-in" in lower and "name" in lower and "email" in lower and "account number" in lower


def test_healthz_fails_without_a_database(tmp_path, mongo_client):
    name = f"vd_t_empty_{uuid.uuid4().hex[:12]}"
    try:
        app = create_app({
            "DATA_DIR": str(tmp_path / "none"),
            "MONGO_URL": TEST_MONGO_URL,
            "MONGO_DB": name,
        })
        assert app.test_client().get("/healthz").status_code == 503
    finally:
        mongo_client.drop_database(name)


def test_backup_and_restore(app, owner, tmp_path, fake_clock, mongo_client):
    item = approve_extra(owner, owner.project())
    link = owner.link(item)
    before = dump(app, owner.id)
    result = app.test_cli_runner().invoke(args=["backup"])
    assert result.exit_code == 0, result.output
    backup = Path(result.output.strip())
    assert backup.exists() and backup.name.endswith(".jsonl.gz")
    assert backup.stat().st_mode & 0o777 == 0o600
    token = link.rsplit("/", 1)[1].encode()
    raw = gzip.decompress(backup.read_bytes())
    assert token not in raw
    lines = [json_util.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    assert len(lines) >= 3
    assert lines[0].get("version") == db.latest_version()
    for doc in lines[1:-1]:
        assert "lease" not in doc
    assert "value" in lines[-1]

    restored_dir = tmp_path / "restored"
    restored_dir.mkdir()
    (restored_dir / "link.key").write_bytes((Path(app.config["DATA_DIR"]) / "link.key").read_bytes())
    second_db = f"vd_t_restored_{uuid.uuid4().hex[:12]}"
    try:
        second = create_app({
            "DATA_DIR": str(restored_dir),
            "MONGO_URL": TEST_MONGO_URL,
            "MONGO_DB": second_db,
        })
        restore_res = second.test_cli_runner().invoke(args=["restore", str(backup)])
        assert restore_res.exit_code == 0, restore_res.output
        cli.initialise(second.config)
        assert dump(second, owner.id) == before
        assert "Already confirmed" in Visitor(second, link).text()

        # Restore into a non-empty database must be refused.
        refused = second.test_cli_runner().invoke(args=["restore", str(backup)])
        assert refused.exit_code != 0
    finally:
        mongo_client.drop_database(second_db)


def test_old_backups_are_removed(app):
    first = Path(cli.backup_now(app.config))
    old = time.time() - 8 * 86400
    os.utime(first, (old, old))
    second = Path(cli.backup_now(app.config))
    assert second.exists() and not first.exists()


def test_cleanup_drops_dead_sessions_and_attempts(app, owner, fake_clock):
    Visitor(app, owner.link(owner.extra(owner.project()))).ask("q")
    fake_clock.forward(days=31)
    cli.initialise(app.config)
    assert owner.one("SELECT COUNT(*) FROM sessions") == 0
    assert owner.one("SELECT COUNT(*) FROM attempts") == 0


def test_cleanup_drops_old_assistant_records(app, fake_clock):
    mdb = db.mongo(app.config)
    now = fake_clock()
    mdb["chats"].insert_many([
        {"_id": "old", "updated_at": now - 86400},
        {"_id": "new", "updated_at": now - 86399},
    ])
    mdb["helper_cards"].insert_many([
        {"_id": "old", "created_at": now - 86400},
        {"_id": "new", "created_at": now - 86399},
    ])
    mdb["helper_photos"].insert_many([
        {"_id": "old", "created_at": now - 86400},
        {"_id": "new", "created_at": now - 86399},
    ])
    mdb["ai_grants"].insert_many([
        {"_id": "old", "started_at": now - 40 * 86400},
        {"_id": "new", "started_at": now - 40 * 86400 + 1},
    ])
    cli.cleanup(app.config["DATA_DIR"], app.config["BACKUP_DAYS"], database=mdb)
    for col in ("chats", "helper_cards", "helper_photos", "ai_grants"):
        ids = [doc["_id"] for doc in mdb[col].find({}, {"_id": 1})]
        assert ids == ["new"], (col, ids)


def test_token_is_nowhere_in_the_database(app, owner):
    item = owner.extra(owner.project())
    token = owner.link(item).rsplit("/", 1)[1]
    mdb = db.mongo(app.config)
    for col in ("workspaces", "sessions", "throttle", "meta"):
        for doc in mdb[col].find({}):
            assert token not in json_util.dumps(doc)


def test_lost_key_keeps_old_links_working(app, owner):
    item = owner.extra(owner.project())
    link = owner.link(item)
    Path(links.key_path(app.config["DATA_DIR"])).unlink()
    assert any("cannot be shown again" in w for w in cli.initialise(app.config))
    assert "Yes, go ahead" in Visitor(app, link).text()
    page = owner.text(f"/items/{item}/share")
    assert "This link can't be shown again" in page and "Make a new version" in page
    assert owner.get("/").status_code == 200
    assert Visitor(app, link).approve().status_code == 303


def build_everything(owner):
    project = owner.project()
    done = approve_extra(owner, project)
    owner.ok(owner.post(f"/items/{done}/billed"))
    note = owner.noted(project)
    ask = int(owner.post(f"/items/{note}/confirm").location.rsplit("/", 1)[1])
    owner.ok(owner.post(f"/items/{ask}/send"))
    visit(owner, ask).ask("why?")
    new = int(owner.post(f"/items/{ask}/revise").location.split("/")[-2])
    owner.ok(owner.post(f"/items/{new}/send"))
    visit(owner, new).approve()
    scope = int(owner.post(f"/projects/{project}/scope").location.split("/")[-2])
    visit(owner, scope).approve()
    return [owner.link(i) for i in (done, ask, new, scope)]


def test_delete_workspace(app, owner):
    mine = build_everything(owner)
    other = Owner(app, "other", "Other")
    theirs = build_everything(other)
    kept = dump(app, other.id)
    gone = owner.id
    nonce, cred = owner.fresh_google()
    wrong = owner.post("/settings/delete", {"business_name": "kite", "nonce": nonce, "credential": cred})
    assert wrong.status_code == 400
    assert owner.post("/settings/delete", {"business_name": "Kite Studio", "nonce": "", "credential": ""}).status_code == 400
    nonce, cred = owner.fresh_google()
    response = owner.post("/settings/delete", {"business_name": "Kite Studio",
                                               "nonce": nonce, "credential": cred})
    assert response.location == "/goodbye"
    assert all(rows == [] for rows in dump(app, gone).values())
    mdb = db.mongo(app.config)
    assert mdb.workspaces.find_one({"_id": gone}) is None
    assert mdb.sessions.count_documents({"workspace_id": gone}) == 0
    for link in mine:
        assert app.test_client().get(link).status_code == 404
    assert owner.get("/").location == "/welcome"
    assert dump(app, other.id) == kept
    for link in theirs:
        assert app.test_client().get(link).status_code == 200


@pytest.mark.parametrize("day,active", [(20, 0), (21, 1), (27, 1), (28, 0)])
def test_report_week_four(app, fake_clock, day, active):
    one = Owner(app, "one", "PRIVATE-NAME")
    fake_clock.forward(days=day)
    one.get("/")
    fake_clock.forward(days=40)
    output = app.test_cli_runner().invoke(args=["report"]).output
    assert f"none\t1\t0\t0\t0\t1\t{active}" in output


def test_report_counts_two_channels(make_app, fake_clock):
    app = make_app(SIGNUP_CODES="AAAA:alpha,BBBB:beta")
    from test_accounts import login_with_google
    a, b = Owner(app, "one", "PRIVATE-NAME"), Owner(app, "two", "PRIVATE-2")
    c = app.test_client()
    login_with_google(app, sub="sub-three", code="BBBB", web=c)
    with whole(app, write=True) as conn:
        conn.execute("UPDATE workspaces SET channel='alpha' WHERE google_sub IN ('sub-one','sub-two')")
    item = approve_extra(a, a.project(), price="4321", title="PRIVATE-EXTRA")
    a.ok(a.post(f"/items/{item}/billed"))
    b.extra(b.project())
    fake_clock.forward(days=29)
    output = app.test_cli_runner().invoke(args=["report"]).output
    assert "alpha\t2\t2\t1\t1\t2\t0" in output and "beta\t1\t0\t0\t0\t1\t0" in output
    assert "Deleted workspaces are not counted." in output
    assert "PRIVATE" not in output and "4321" not in output


def test_migration_copies_an_existing_database_first(app, owner, monkeypatch, tmp_path):
    found = db.migrations()
    old_version = found[-1][0]
    new_version = old_version + 1
    extra = tmp_path / f"{new_version:03d}_more.sql"
    extra.write_text(f"BEGIN; CREATE TABLE more(x); PRAGMA user_version = {new_version}; COMMIT;")
    monkeypatch.setattr(db, "migrations", lambda: found + [(new_version, extra)])
    cli.initialise(app.config)
    backups = list(Path(app.config["DATA_DIR"], "backups").glob("before-migration-*.jsonl.gz"))
    assert len(backups) == 1
    first_line = gzip.decompress(backups[0].read_bytes()).decode("utf-8").splitlines()[0]
    assert json_util.loads(first_line)["version"] == old_version
    assert db.version(db.mongo(app.config)) == new_version
    monkeypatch.setattr(db, "migrations", lambda: found)
    with pytest.raises(SystemExit):
        cli.initialise(app.config)
    assert app.test_client().get("/healthz").status_code == 503
