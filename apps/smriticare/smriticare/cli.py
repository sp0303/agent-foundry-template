"""Operator commands. Output is in English and never names a person or a condition."""
import gzip
import importlib
import json
import logging
import os
import shutil
import time
from datetime import datetime, timedelta, timezone

import click
from flask import current_app

from . import ai, auth, clock, db, files
from .ai import accuracy, photo
from .config import NOTICE_FACTS
from .store import DEAD_AFTER, DRAFT_LIFE, count_month

log = logging.getLogger("smriticare")
DAY = 86400


def _stamp() -> str:
    return datetime.fromtimestamp(clock.now(), timezone.utc).strftime("%Y%m%d-%H%M%S")


def clean_up(cfg: dict, backup_days: int) -> None:
    """Expired sessions, throttle entries, form keys and backups, and files nothing points to."""
    data_dir = cfg["DATA_DIR"]
    now = clock.now()
    old = time.time() - 3600
    uploads = os.path.join(data_dir, "uploads")
    # List before reading the database: whatever is listed and still has no row then is
    # an orphan, except an upload in flight, which the age check protects.
    found = [(int(folder.name), folder.path, list(os.scandir(folder.path)))
             for folder in os.scandir(uploads) if folder.is_dir() and folder.name.isdigit()]
    database = db.mongo(cfg)
    database["sessions"].delete_many({
        "$or": [
            {"last_seen_at": {"$lte": now - auth.IDLE}},
            {"created_at": {"$lte": now - auth.LIFETIME}},
        ]
    })
    database["throttle"].delete_many({"last": {"$lte": now - DAY}})
    cutoff_day = (clock.today() - timedelta(days=30)).isoformat()
    families = set()
    stored = set()
    for fid in list(db.each_family(database)):
        families.add(fid)
        with db.tx(fid, database=database) as conn:
            conn.execute("DELETE FROM used_forms WHERE at<=?", (now - DAY,))
            conn.execute(
                "DELETE FROM slip_reads WHERE started_at <= CASE status WHEN 'running' THEN ? ELSE ? END",
                (now - DEAD_AFTER, now - DRAFT_LIFE),
            )
            conn.execute("DELETE FROM ai_family_days WHERE day < ?", (cutoff_day,))
            for row in conn.execute("SELECT family_id, stored_name FROM reports"):
                stored.add((row[0], row[1]))

    for family_id, path, entries in found:
        for entry in entries:
            if (family_id, entry.name) not in stored and entry.stat().st_mtime < old:
                os.unlink(entry.path)
        if family_id not in families:  # a deletion that was interrupted
            try:
                os.rmdir(path)
            except OSError:
                pass  # something recent is still in it
    for entry in os.scandir(os.path.join(data_dir, "tmp")):
        if entry.is_file() and entry.stat().st_mtime < old:
            os.unlink(entry.path)

    for entry in os.scandir(os.path.join(data_dir, "backups")):
        name = entry.name
        for suffix in (".jsonl.gz", ".db"):
            name = name.removesuffix(suffix)
        stamp = name.split("-")
        try:  # ...-YYYYmmdd-HHMMSS, with an optional counter
            start = next(i for i, part in enumerate(stamp) if len(part) == 8 and part.isdigit())
            made = datetime.strptime("-".join(stamp[start:start + 2]), "%Y%m%d-%H%M%S")
        except (StopIteration, ValueError):
            continue
        if now - made.replace(tzinfo=timezone.utc).timestamp() > backup_days * DAY:
            if entry.is_dir():
                shutil.rmtree(entry.path, ignore_errors=True)
            else:
                os.unlink(entry.path)


def _write_families_jsonl(database, path: str) -> list[tuple[int, str]]:
    """Write families.jsonl.gz (first line schema version, last line counter, no sessions).
    Returns (family_id, stored_name) pairs for all reports."""
    reports = []
    schema_ver = db.version(database)
    counter_doc = database["meta"].find_one({"_id": "family_id"}, {"value": 1})
    counter = int(counter_doc["value"]) if counter_doc and "value" in counter_doc else 0
    tmp = path + ".tmp"
    with gzip.open(tmp, "wt", encoding="utf-8") as out:
        out.write(json.dumps({"schema": schema_ver}, ensure_ascii=False) + "\n")
        for doc in database["families"].find({}).sort("_id", 1):
            doc.pop("lease", None)
            out.write(json.dumps(doc, ensure_ascii=False) + "\n")
            for row in (doc.get("tables") or {}).get("reports") or []:
                reports.append((doc["_id"], row["stored_name"]))
        out.write(json.dumps({"family_id": counter}, ensure_ascii=False) + "\n")
    os.replace(tmp, path)
    return reports


def backup_now(cfg: dict, cleanup_first: bool = True, filename: str | None = None) -> str:
    """Write a standalone gzip JSONL dump of families (used before migrations)."""
    data_dir = cfg["DATA_DIR"]
    db.make_dirs(data_dir)
    if cleanup_first:
        clean_up(cfg, cfg["BACKUP_DAYS"])
    database = db.mongo(cfg)
    target = os.path.join(data_dir, "backups", filename or f"smriticare-{_stamp()}.jsonl.gz")
    _write_families_jsonl(database, target)
    return target


def make_backup(cfg: dict) -> str:
    """A consistent copy of the families and the files they list. Safe while running."""
    data_dir = cfg["DATA_DIR"]
    db.make_dirs(data_dir)
    stamp = _stamp()
    target = os.path.join(data_dir, "backups", f"smriticare-{stamp}")
    counter = 1
    while os.path.exists(target):
        counter += 1
        target = os.path.join(data_dir, "backups", f"smriticare-{stamp}-{counter}")
    os.makedirs(os.path.join(target, "uploads"), mode=0o700)
    database = db.mongo(cfg)
    rows = _write_families_jsonl(database, os.path.join(target, "families.jsonl.gz"))
    for family_id, stored_name in rows:
        folder = os.path.join(target, "uploads", str(family_id))
        os.makedirs(folder, mode=0o700, exist_ok=True)
        try:
            os.link(files.path_for(data_dir, family_id, stored_name), os.path.join(folder, stored_name))
        except FileNotFoundError:
            log.warning("backup: a report file is missing for family %s", family_id)
    return target


def _restore_from(cfg: dict, source: str) -> int:
    """Restore families (and uploads if a folder) into an empty database."""
    data_dir = cfg["DATA_DIR"]
    db.make_dirs(data_dir)
    database = db.mongo(cfg)
    if database["families"].count_documents({}) > 0:
        raise click.ClickException("cannot restore: database already contains families")
    if os.path.isdir(source):
        dump_path = os.path.join(source, "families.jsonl.gz")
        uploads_src = os.path.join(source, "uploads")
    else:
        dump_path = source
        uploads_src = None
    if not os.path.isfile(dump_path):
        raise click.ClickException(f"backup file not found: {dump_path}")
    with gzip.open(dump_path, "rt", encoding="utf-8") as fh:
        lines = [line for line in (ln.strip() for ln in fh) if line]
    if len(lines) < 2:
        raise click.ClickException("backup file is incomplete")
    header = json.loads(lines[0])
    footer = json.loads(lines[-1])
    if "schema" not in header or "family_id" not in footer:
        raise click.ClickException("backup file header or footer is invalid")
    docs = []
    for line in lines[1:-1]:
        doc = json.loads(line)
        doc.pop("lease", None)
        docs.append(doc)
    if docs:
        database["families"].insert_many(docs)
    database["meta"].replace_one(
        {"_id": "schema"}, {"_id": "schema", "version": int(header["schema"])}, upsert=True
    )
    database["meta"].replace_one(
        {"_id": "family_id"}, {"_id": "family_id", "value": int(footer["family_id"])}, upsert=True
    )
    db.ensure_indexes(database)
    if uploads_src and os.path.isdir(uploads_src):
        uploads_dst = os.path.join(data_dir, "uploads")
        shutil.copytree(uploads_src, uploads_dst, dirs_exist_ok=True)
    return len(docs)


def channel_counts(database, signed_up_before: int | None = None) -> list:
    totals = {}
    for fid in db.each_family(database):
        with db.tx(fid, database=database, write=False) as conn:
            rows = conn.execute(
                "SELECT channel, COUNT(*), COUNT(first_brief_at), COUNT(first_wrapup_at), "
                "COUNT(second_member_at), COALESCE(SUM(second_visit_brief_at - created_at <= ?), 0) "
                "FROM families WHERE (? IS NULL OR created_at < ?) GROUP BY channel",
                (90 * DAY, signed_up_before, signed_up_before),
            ).fetchall()
        for row in rows:
            channel = row[0]
            prev = totals.get(channel, (0, 0, 0, 0, 0))
            totals[channel] = tuple(prev[i] + (row[i + 1] or 0) for i in range(5))
    return [(channel, *totals[channel]) for channel in sorted(totals)]


def register(app) -> None:
    @app.cli.command("init")
    def init():
        """Create or update the database, then tidy up."""
        config = current_app.config
        db.make_dirs(config["DATA_DIR"])
        db.migrate(config)
        clean_up(config, config["BACKUP_DAYS"])
        empty = [n for n in ("OPERATOR_NAME", "OPERATOR_CONTACT", "OPERATOR_COUNTRY") if not config[n]]
        if empty:
            click.echo(f"Warning: set {', '.join(empty)}; the privacy page is incomplete without them.", err=True)
        if config["AI_PROVIDER"] and not config["AI_NOTICE"]:
            missing = ", ".join(n for n in NOTICE_FACTS if not config[n].strip())
            click.echo(f"Warning: photo reading stays off until you set {missing}.", err=True)
        click.echo(f"Ready: {config['DATA_DIR']}")

    @app.cli.command("backup")
    def backup():
        """Write a backup under DATA_DIR/backups, then tidy up."""
        config = current_app.config
        target = make_backup(config)
        clean_up(config, config["BACKUP_DAYS"])
        click.echo(f"Backup written: {target}")

    @app.cli.command("restore")
    @click.argument("source", type=click.Path(exists=True))
    def restore(source):
        """Restore families and uploads from a backup folder or families.jsonl.gz into an empty database."""
        config = current_app.config
        count = _restore_from(config, source)
        click.echo(f"Restored {count} families from: {source}")

    @app.cli.command("end-sessions")
    def end_sessions():
        """Log everybody out and withdraw open invites. Run after restoring a backup."""
        database = db.mongo(current_app.config)
        ended = database["sessions"].delete_many({}).deleted_count
        invites = 0
        consents = 0
        now = clock.now()
        for fid in list(db.each_family(database)):
            with db.tx(fid, database=database) as conn:
                invites += conn.execute("DELETE FROM invites WHERE used_at IS NULL").rowcount
                # A restored backup would otherwise undo an opt-out and offer saved drafts again.
                consents += conn.execute(
                    "UPDATE ai_consents SET withdrawn_by='operator', withdrawn_at=? WHERE withdrawn_at IS NULL",
                    (now,),
                ).rowcount
                conn.execute("DELETE FROM slip_reads")
        click.echo(f"Ended {ended} sessions and withdrew {invites} open invites.")
        click.echo(f"Turned photo reading off for {consents} families and deleted unsaved drafts.")
        click.echo("Passwords and members are as they were at the backup: repeat later removals and resets.")

    @app.cli.command("check-slips")
    @click.argument("folder", type=click.Path(exists=True, file_okay=False))
    @click.option("--max-wrong", type=click.FloatRange(0, 100), default=2.0,
                  help="Percent of expected rows that may have a wrong name, strength or timing.")
    @click.option("--max-invented", type=click.IntRange(0), default=0)
    @click.option("--max-missed", type=click.FloatRange(0, 100), default=5.0,
                  help="Percent of expected rows that may be missed.")
    def check_slips(folder, max_wrong, max_invented, max_missed):
        """Read the photos in FOLDER and compare them with its expected.csv. Prints counts only."""
        config = current_app.config
        if config["AI_PROVIDER"] in ("", "fake"):
            raise click.ClickException("set AI_PROVIDER, AI_MODEL and AI_API_KEY to a real provider first")
        adapter = importlib.import_module(f"smriticare.ai.{config['AI_PROVIDER']}")
        kinds = {"bad_answer": "cut or garbled", "timeout": "timeout"}
        wanted = accuracy.expected(folder)
        results, failures = [], {}
        database = db.mongo(config)
        for name, rows in wanted.items():
            read = None
            try:
                jpeg = photo.prepare(os.path.join(folder, name))
                if not count_month(clock.today().strftime("%Y-%m"), config["AI_MONTHLY_READS"], database=database):
                    raise click.ClickException("this month's budget for reads is used up")
                draft = ai.check(adapter.read(
                    jpeg, instructions=ai.INSTRUCTIONS, schema=ai.SCHEMA, model=config["AI_MODEL"],
                    key=config["AI_API_KEY"], deadline=time.monotonic() + config["AI_TIMEOUT_S"]))
                read = draft["medicines"] if draft["readable"] else None
                kind = None if draft["readable"] else "unreadable"
            except photo.BadPhoto:
                kind = "other"
            except ai.SlipError as error:
                kind = kinds.get(error.kind, "other")
            if kind:
                failures[kind] = failures.get(kind, 0) + 1
            results.append((rows, read))
        lines, passed = accuracy.score(results, max_wrong, max_invented, max_missed)
        click.echo(f"provider: {config['AI_PROVIDER']}, model: {config['AI_MODEL']}, date: {clock.today()}")
        for kind, number in sorted(failures.items()):
            click.echo(f"slips not read ({kind}): {number}")
        click.echo("\n".join(lines))
        if not passed:
            raise SystemExit(1)

    @app.cli.command("reset-owner")
    @click.argument("login")
    def reset_owner(login):
        """Give a locked-out owner a temporary password and a new recovery code.

        Check who is asking before you run this."""
        temporary, password_hash = auth.temporary_password()
        code = auth.new_recovery_code()
        database = db.mongo(current_app.config)
        found = db.by_login(login.strip().lower(), database=database)
        if found is None or found[1]["role"] != "owner":
            raise click.ClickException("that is not the login name of a family's owner")
        family_id, user = found
        with db.tx(family_id, database=database) as conn:
            auth.apply_temporary(conn, user["id"], password_hash)
            conn.execute("UPDATE users SET recovery_hash=? WHERE id=?",
                         (auth.recovery_digest(code), user["id"]))
        click.echo("Shown once. Pass these to the owner safely.")
        click.echo(f"Temporary password: {temporary}")
        click.echo(f"New recovery code:  {code}")

    @app.cli.command("report")
    @click.option("--signed-up-before", type=click.DateTime(["%Y-%m-%d"]),
                  help="Leave out families too new to have had 90 days.")
    def report(signed_up_before):
        """Counts per sign-up channel. No names, logins or health details."""
        before = clock.start_of_day(signed_up_before.date()) if signed_up_before else None
        rows = channel_counts(db.mongo(current_app.config), before)
        head = ("channel", "families", "first_brief", "first_wrapup", "second_member",
                "second_visit_brief_90d")
        click.echo("  ".join(f"{name:<30}" if i == 0 else name for i, name in enumerate(head)))
        for row in rows:
            click.echo("  ".join(f"{value:<30}" if i == 0 else f"{value:>{len(head[i])}}"
                                 for i, value in enumerate(row)))
        click.echo("Deleted families are not counted.")
