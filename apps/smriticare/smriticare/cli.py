"""Operator commands. Output is in English and never names a person or a condition."""
import importlib
import logging
import os
import shutil
import sqlite3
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


def clean_up(data_dir: str, backup_days: int) -> None:
    """Expired sessions, attempts, form keys and backups, and files nothing points to."""
    now = clock.now()
    old = time.time() - 3600
    uploads = os.path.join(data_dir, "uploads")
    # List before reading the database: whatever is listed and still has no row then is
    # an orphan, except an upload in flight, which the age check protects.
    found = [(int(folder.name), folder.path, list(os.scandir(folder.path)))
             for folder in os.scandir(uploads) if folder.is_dir() and folder.name.isdigit()]
    conn = db.connect(data_dir)
    try:
        with db.tx(conn):
            conn.execute("DELETE FROM sessions WHERE last_seen_at<=? OR created_at<=?",
                         (now - auth.IDLE, now - auth.LIFETIME))
            conn.execute("DELETE FROM attempts WHERE at<=?", (now - DAY,))
            conn.execute("DELETE FROM used_forms WHERE at<=?", (now - DAY,))
            conn.execute("DELETE FROM slip_reads WHERE started_at <= CASE status WHEN 'running' THEN ? ELSE ? END",
                         (now - DEAD_AFTER, now - DRAFT_LIFE))
            conn.execute("DELETE FROM ai_family_days WHERE day < ?",
                         ((clock.today() - timedelta(days=30)).isoformat(),))
        families = {row[0] for row in conn.execute("SELECT id FROM families")}
        stored = {(row[0], row[1]) for row in conn.execute("SELECT family_id, stored_name FROM reports")}
    finally:
        conn.close()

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
        stamp = entry.name.removesuffix(".db").split("-")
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


def make_backup(data_dir: str) -> str:
    """A consistent copy of the database and the files it lists. Safe while running."""
    stamp = datetime.fromtimestamp(clock.now(), timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = os.path.join(data_dir, "backups", f"smriticare-{stamp}")
    counter = 1
    while os.path.exists(target):
        counter += 1
        target = os.path.join(data_dir, "backups", f"smriticare-{stamp}-{counter}")
    os.makedirs(os.path.join(target, "uploads"), mode=0o700)
    source = db.connect(data_dir)
    copy = sqlite3.connect(os.path.join(target, "smriticare.db"))
    try:
        source.backup(copy)
        rows = copy.execute("SELECT family_id, stored_name FROM reports").fetchall()
    finally:
        copy.close()
        source.close()
    for family_id, stored_name in rows:
        folder = os.path.join(target, "uploads", str(family_id))
        os.makedirs(folder, mode=0o700, exist_ok=True)
        try:
            os.link(files.path_for(data_dir, family_id, stored_name), os.path.join(folder, stored_name))
        except FileNotFoundError:
            log.warning("backup: a report file is missing for family %s", family_id)
    return target


def channel_counts(conn, signed_up_before: int | None = None) -> list:
    return conn.execute(
        "SELECT channel, COUNT(*), COUNT(first_brief_at), COUNT(first_wrapup_at), COUNT(second_member_at), "
        "COALESCE(SUM(second_visit_brief_at - created_at <= ?), 0) FROM families "
        "WHERE (? IS NULL OR created_at < ?) GROUP BY channel ORDER BY channel",
        (90 * DAY, signed_up_before, signed_up_before)).fetchall()


def register(app) -> None:
    @app.cli.command("init")
    def init():
        """Create or update the database, then tidy up."""
        config = current_app.config
        db.migrate(config["DATA_DIR"])
        clean_up(config["DATA_DIR"], config["BACKUP_DAYS"])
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
        target = make_backup(config["DATA_DIR"])
        clean_up(config["DATA_DIR"], config["BACKUP_DAYS"])
        click.echo(f"Backup written: {target}")

    @app.cli.command("end-sessions")
    def end_sessions():
        """Log everybody out and withdraw open invites. Run after restoring a backup."""
        conn = db.connect(current_app.config["DATA_DIR"])
        try:
            with db.tx(conn):
                ended = conn.execute("DELETE FROM sessions").rowcount
                invites = conn.execute("DELETE FROM invites WHERE used_at IS NULL").rowcount
                # A restored backup would otherwise undo an opt-out and offer saved drafts again.
                consents = conn.execute("UPDATE ai_consents SET withdrawn_by='operator', withdrawn_at=? "
                                        "WHERE withdrawn_at IS NULL", (clock.now(),)).rowcount
                conn.execute("DELETE FROM slip_reads")
        finally:
            conn.close()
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
        conn = db.connect(config["DATA_DIR"])
        try:
            for name, rows in wanted.items():
                read = None
                try:
                    jpeg = photo.prepare(os.path.join(folder, name))
                    with db.tx(conn):
                        if not count_month(conn, clock.today().strftime("%Y-%m"), config["AI_MONTHLY_READS"]):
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
        finally:
            conn.close()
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
        conn = db.connect(current_app.config["DATA_DIR"])
        try:
            with db.tx(conn):
                user = conn.execute("SELECT id, role FROM users WHERE login_name=?",
                                    (login.strip().lower(),)).fetchone()
                if user is None or user["role"] != "owner":
                    raise click.ClickException("that is not the login name of a family's owner")
                auth.apply_temporary(conn, user["id"], password_hash)
                conn.execute("UPDATE users SET recovery_hash=? WHERE id=?",
                             (auth.recovery_digest(code), user["id"]))
        finally:
            conn.close()
        click.echo("Shown once. Pass these to the owner safely.")
        click.echo(f"Temporary password: {temporary}")
        click.echo(f"New recovery code:  {code}")

    @app.cli.command("report")
    @click.option("--signed-up-before", type=click.DateTime(["%Y-%m-%d"]),
                  help="Leave out families too new to have had 90 days.")
    def report(signed_up_before):
        """Counts per sign-up channel. No names, logins or health details."""
        before = clock.start_of_day(signed_up_before.date()) if signed_up_before else None
        conn = db.connect(current_app.config["DATA_DIR"])
        try:
            rows = channel_counts(conn, before)
        finally:
            conn.close()
        head = ("channel", "families", "first_brief", "first_wrapup", "second_member",
                "second_visit_brief_90d")
        click.echo("  ".join(f"{name:<30}" if i == 0 else name for i, name in enumerate(head)))
        for row in rows:
            click.echo("  ".join(f"{value:<30}" if i == 0 else f"{value:>{len(head[i])}}"
                                 for i, value in enumerate(row)))
        click.echo("Deleted families are not counted.")
