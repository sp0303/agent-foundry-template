"""Operator commands: init, backup, restore, after-restore, reset-owner, report."""
import gzip
import os
import sys
import time

import click
from bson import json_util
from flask import current_app

from . import auth, clock, db, export, links


def _stamp():
    now = time.time_ns()
    return clock.local(now // 1_000_000_000).strftime("%Y%m%d-%H%M%S") \
        + f"-{now % 1_000_000_000 // 1000:06d}"


def _backup_dir(data_dir):
    folder = os.path.join(data_dir, "backups")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    return folder


def cleanup(data_dir, backup_days, database=None):
    """Drop dead sessions, old throttle records, stale devices and expired backups."""
    now = clock.now()
    database = database if database is not None else db.mongo()
    database["sessions"].delete_many({
        "$or": [
            {"last_seen_at": {"$lte": now - auth.IDLE}},
            {"created_at": {"$lte": now - auth.TOTAL}},
        ]
    })
    database["throttle"].delete_many({"last": {"$lte": now - 86400}})
    database["devices"].delete_many({"created_at": {"$lte": now - auth.DEVICE_LIFE}})
    workspaces = set(db.each_workspace(database))
    for name in os.listdir(data_dir):  # locks of workspaces deleted by hand, as after a restore
        lock = export.LOCK_NAME.fullmatch(name)
        if lock and int(lock[1]) not in workspaces:
            os.remove(os.path.join(data_dir, name))
    folder = _backup_dir(data_dir)
    for name in os.listdir(folder):
        file = os.path.join(folder, name)
        if name.endswith(".jsonl.gz") and os.path.getmtime(file) < time.time() - backup_days * 86400:
            os.remove(file)


def initialise(cfg):
    """Returns warnings. Safe to run at every start."""
    data_dir = cfg["DATA_DIR"]
    os.umask(0o077)
    os.makedirs(data_dir, mode=0o700, exist_ok=True)
    _backup_dir(data_dir)
    database = db.mongo(cfg)
    db.migrate(cfg)
    warnings = []
    if not os.path.exists(links.key_path(data_dir)):
        sent = database["workspaces"].count_documents(
            {"tables.items.link_hash": {"$type": "string"}},
            limit=1,
        )
        if sent:
            warnings.append("link.key was missing: links already sent still work, "
                            "but cannot be shown again")
        links.create_key(data_dir)
    cleanup(data_dir, cfg["BACKUP_DAYS"], database=database)
    if not cfg["OPERATOR_NAME"] or not cfg["OPERATOR_CONTACT"]:
        warnings.append("set OPERATOR_NAME and OPERATOR_CONTACT; the privacy page needs them")
    return warnings


def after_restore(cfg=None):
    """A restored database has forgotten every change since the backup, so trust none of the old
    ways in. Returns the login names, each of which now needs `reset-owner`."""
    now = clock.now()
    database = db.mongo(cfg)
    database["sessions"].delete_many({})
    database["devices"].delete_many({})
    database["throttle"].delete_many({})
    names = []
    # Any link not yet answered with a yes may have been withdrawn or cut off since.
    current = ("COALESCE((SELECT link_hash FROM fresh_links f WHERE f.item_id=i.id "
               "ORDER BY f.rowid DESC LIMIT 1), i.link_hash)")
    for wid in db.each_workspace(database):
        with db.tx(wid, database=database) as conn:
            row = conn.execute("SELECT login_name FROM workspaces WHERE id=?", (wid,)).fetchone()
            if row is None:
                continue
            names.append(row["login_name"])
            conn.execute(
                "UPDATE workspaces SET password_hash=?, recovery_hash=? WHERE id=?",
                (auth.DISABLED, auth.DISABLED, wid),
            )
            conn.execute(
                "INSERT INTO dead_links(link_hash, item_id, workspace_id, reason, cut_at) "
                f"SELECT {current}, id, workspace_id, 'restore', ? FROM items i "
                "WHERE sent_at IS NOT NULL AND status<>'approved' AND NOT EXISTS "
                f"(SELECT 1 FROM dead_links d WHERE d.link_hash={current})",
                (now,),
            )
            conn.execute(
                "UPDATE items SET status='withdrawn', closed_at=? "
                "WHERE status='sent' AND expires_at > ?",
                (now, now),
            )
    return names


def backup_now(cfg, cleanup_first=True, filename=None):
    """Write a gzipped JSONL backup of workspaces (without lease or sessions)."""
    data_dir = cfg["DATA_DIR"]
    os.umask(0o077)
    database = db.mongo(cfg)
    schema_ver = db.version(database)
    has_workspaces = bool(database["workspaces"].count_documents({}, limit=1))
    if schema_ver == 0 and not has_workspaces:
        raise SystemExit("no database to back up")
    if cleanup_first:
        cleanup(data_dir, cfg["BACKUP_DAYS"], database=database)
    target = os.path.join(_backup_dir(data_dir), filename or f"{_stamp()}.jsonl.gz")
    counter_doc = database["meta"].find_one({"_id": "workspace_id"}, {"value": 1})
    counter = int(counter_doc["value"]) if counter_doc and "value" in counter_doc else 0
    max_wid = 0
    with gzip.open(target, "wt", encoding="utf-8") as out:
        out.write(json_util.dumps({"type": "schema", "version": schema_ver}) + "\n")
        for doc in database["workspaces"].find({}).sort("_id", 1):
            doc.pop("lease", None)
            max_wid = max(max_wid, int(doc["_id"]))
            out.write(json_util.dumps(doc) + "\n")
        out.write(json_util.dumps({"type": "workspace_id", "value": max(counter, max_wid)}) + "\n")
    return target


def restore_from(file_path, cfg):
    """Restore a .jsonl.gz backup into an empty database."""
    database = db.mongo(cfg)
    if database["workspaces"].count_documents({}, limit=1):
        raise SystemExit("database is not empty; restore only works into an empty database")
    if not os.path.exists(file_path):
        raise SystemExit(f"backup file not found: {file_path}")
    try:
        with gzip.open(file_path, "rt", encoding="utf-8") as handle:
            lines = [json_util.loads(line) for line in handle if line.strip()]
    except (OSError, ValueError) as error:
        raise SystemExit(f"could not read backup: {type(error).__name__}") from None
    if len(lines) < 2:
        raise SystemExit("backup file is incomplete")
    header, body, footer = lines[0], lines[1:-1], lines[-1]
    if header.get("type") != "schema" or not isinstance(header.get("version"), int):
        raise SystemExit("backup file is missing schema header")
    if footer.get("type") != "workspace_id" or not isinstance(footer.get("value"), int):
        raise SystemExit("backup file is missing workspace_id counter")
    schema_ver = header["version"]
    if schema_ver > db.latest_version():
        raise SystemExit("database is newer than this version of the app")
    db.ensure_indexes(database)
    database["sessions"].delete_many({})
    database["devices"].delete_many({})
    database["throttle"].delete_many({})
    max_wid = 0
    for doc in body:
        doc.pop("lease", None)
        max_wid = max(max_wid, int(doc["_id"]))
    inserted_ids = []
    if body:
        try:
            for doc in body:
                database["workspaces"].insert_one(doc)
                inserted_ids.append(doc["_id"])
        except Exception as error:
            if inserted_ids:
                database["workspaces"].delete_many({"_id": {"$in": inserted_ids}})
            raise SystemExit(f"restore failed while inserting workspaces: {type(error).__name__}") from None
    present = database["meta"].find_one({"_id": "workspace_id"}, {"value": 1})
    present_val = int(present["value"]) if present and "value" in present else 0
    database["meta"].replace_one(
        {"_id": "workspace_id"},
        {"_id": "workspace_id", "value": max(present_val, footer["value"], max_wid)},
        upsert=True,
    )
    database["meta"].replace_one(
        {"_id": "schema"},
        {"_id": "schema", "version": schema_ver},
        upsert=True,
    )
    return len(body)


REPORT_COLUMNS = ["channel", "workspaces", "first_extra_sent", "first_approval", "first_billed",
                  "28_days_old", "active_week_4"]


def report_rows(cfg=None):
    database = db.mongo(cfg)
    cutoff = clock.now() - 28 * 86400
    by_channel = {}
    for doc in database["workspaces"].find({}, {"tables.workspaces": 1}):
        rows = (doc.get("tables") or {}).get("workspaces") or []
        if not rows:
            continue
        ws = rows[0]
        counts = by_channel.setdefault(ws["channel"], [0, 0, 0, 0, 0, 0])
        counts[0] += 1
        if ws.get("first_sent_at") is not None:
            counts[1] += 1
        if ws.get("first_approval_at") is not None:
            counts[2] += 1
        if ws.get("first_billed_at") is not None:
            counts[3] += 1
        if ws["created_at"] <= cutoff:
            counts[4] += 1
            if ws.get("week4_active_at") is not None:
                counts[5] += 1
    return [(ch, *by_channel[ch]) for ch in sorted(by_channel)]


def register(app):
    @app.cli.command("init")
    def init_command():
        """Create the data folder, key and database."""
        for warning in initialise(current_app.config):
            click.echo(f"warning: {warning}", err=True)
        click.echo("ready")

    @app.cli.command("backup")
    def backup_command():
        """Write a copy of the database into DATA_DIR/backups."""
        click.echo(backup_now(current_app.config))

    @app.cli.command("restore")
    @click.argument("file")
    def restore_command(file):
        """Restore a backup file into an empty database."""
        count = restore_from(file, current_app.config)
        click.echo(f"restored {count} workspaces")

    @app.cli.command("after-restore")
    def after_restore_command():
        """Run once on a restored database, before starting the app."""
        names = after_restore(current_app.config)
        click.echo("Everyone is signed out. Passwords, recovery codes and open links no longer work.")
        click.echo("After checking who is asking, run reset-owner for each:")
        for name in names:
            click.echo(f"  {name}")

    @app.cli.command("reset-owner")
    @click.argument("login_name")
    def reset_command(login_name):
        """Disable the password and print a new recovery code. Check who is asking first."""
        database = db.mongo(current_app.config)
        found = db.by_login(login_name.lower(), database=database)
        if found is None:
            click.echo("no such login name", err=True)
            sys.exit(1)
        wid = found["id"]
        code = auth.new_recovery_code()
        with db.tx(wid, database=database) as conn:
            # The old password and code stop working now, not when the new code is used.
            conn.execute(
                "UPDATE workspaces SET password_hash=?, recovery_hash=? WHERE id=?",
                (auth.DISABLED, auth.recovery_digest(code), wid),
            )
            auth.end_all(wid, database)
        click.echo(f"recovery code: {code}")

    @app.cli.command("report")
    def report_command():
        """Counts by sign-up channel. No names, no amounts."""
        rows = report_rows(current_app.config)
        click.echo("\t".join(REPORT_COLUMNS))
        for row in rows:
            click.echo("\t".join(str(cell or 0) if i else str(cell) for i, cell in enumerate(row)))
        click.echo("Deleted workspaces are not counted.")
