"""Operator commands: init, backup, after-restore, reset-owner, report."""
import os
import sqlite3
import sys
import time
from datetime import date

import click
from flask import current_app

from . import auth, clock, db, drafting, export, links


def _stamp():
    now = time.time_ns()
    return clock.local(now // 1_000_000_000).strftime("%Y%m%d-%H%M%S") \
        + f"-{now % 1_000_000_000 // 1000:06d}"


def _backup_dir(data_dir):
    folder = os.path.join(data_dir, "backups")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    return folder


DAYS_KEPT = 35                # AI day counts
CONSENT_KEPT = 365 * 86400    # withdrawn AI consents


def _clean_drafting(conn, now):
    """Pasted text goes after seven days; what AI added to a draft goes once it is history."""
    old = now - drafting.TEXT_KEPT
    conn.execute("UPDATE ai_pastes SET text=NULL WHERE started_at <= ?", (old,))
    conn.execute("DELETE FROM ai_drafts WHERE item_id NOT IN (SELECT id FROM items_now "
                 "WHERE status='draft' OR (status='sent' AND expires_at > ?))", (now,))
    conn.execute("DELETE FROM ai_pastes WHERE started_at <= ? AND id NOT IN "
                 "(SELECT paste_id FROM ai_drafts WHERE paste_id IS NOT NULL)", (old,))
    oldest = date.fromordinal(clock.local(now).date().toordinal() - DAYS_KEPT).isoformat()
    conn.execute("DELETE FROM ai_workspace_days WHERE day < ?", (oldest,))
    conn.execute("DELETE FROM ai_consents WHERE withdrawn_at <= ?", (now - CONSENT_KEPT,))


def cleanup(data_dir, backup_days):
    """Drop dead sessions, old throttle records and expired backups."""
    now = clock.now()
    conn = db.connect(db.path(data_dir))
    try:
        with db.tx(conn):
            conn.execute("DELETE FROM sessions WHERE last_seen_at <= ? OR created_at <= ?",
                         (now - auth.IDLE, now - auth.TOTAL))
            conn.execute("DELETE FROM attempts WHERE at <= ?", (now - 86400,))
            conn.execute("DELETE FROM devices WHERE created_at <= ?", (now - auth.DEVICE_LIFE,))
            if db.version(conn) >= 3:  # a backup may run before `init` has migrated
                _clean_drafting(conn, now)
        if db.version(conn) >= 3:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")  # deleted text does not wait in the log
        workspaces = {row[0] for row in conn.execute("SELECT id FROM workspaces")}
    finally:
        conn.close()
    for name in os.listdir(data_dir):  # locks of workspaces deleted by hand, as after a restore
        lock = export.LOCK_NAME.fullmatch(name)
        if lock and int(lock[1]) not in workspaces:
            os.remove(os.path.join(data_dir, name))
    folder = _backup_dir(data_dir)
    for name in os.listdir(folder):
        file = os.path.join(folder, name)
        if name.endswith(".db") and os.path.getmtime(file) < time.time() - backup_days * 86400:
            os.remove(file)


def initialise(cfg):
    """Returns warnings. Safe to run at every start."""
    data_dir = cfg["DATA_DIR"]
    os.umask(0o077)
    os.makedirs(data_dir, mode=0o700, exist_ok=True)
    _backup_dir(data_dir)
    db.migrate(data_dir, f"before-migration-{_stamp()}.db")
    warnings = []
    if not os.path.exists(links.key_path(data_dir)):
        conn = db.connect(db.path(data_dir))
        try:
            sent = conn.execute("SELECT COUNT(*) FROM items WHERE link_hash IS NOT NULL").fetchone()[0]
        finally:
            conn.close()
        if sent:
            warnings.append("link.key was missing: links already sent still work, "
                            "but cannot be shown again")
        links.create_key(data_dir)
    cleanup(data_dir, cfg["BACKUP_DAYS"])
    if not cfg["OPERATOR_NAME"] or not cfg["OPERATOR_CONTACT"]:
        warnings.append("set OPERATOR_NAME and OPERATOR_CONTACT; the privacy page needs them")
    if cfg["AI_MISSING"]:
        warnings.append("AI drafting stays off until these are set: " + ", ".join(cfg["AI_MISSING"]))
    return warnings


def after_restore(data_dir):
    """A restored database has forgotten every change since the backup, so trust none of the old
    ways in. Returns the login names, each of which now needs `reset-owner`."""
    now = clock.now()
    conn = db.connect(db.path(data_dir))
    try:
        with db.tx(conn):
            names = [r[0] for r in conn.execute("SELECT login_name FROM workspaces ORDER BY id")]
            conn.execute("UPDATE workspaces SET password_hash=?, recovery_hash=?",
                         (auth.DISABLED, auth.DISABLED))
            for table in ("sessions", "devices", "attempts"):
                conn.execute(f"DELETE FROM {table}")
            # An opt-out or a deleted message since the backup is forgotten too.
            if db.version(conn) >= 3:
                conn.execute("UPDATE ai_consents SET withdrawn_at=? WHERE withdrawn_at IS NULL",
                             (now,))
                conn.execute("DELETE FROM ai_pastes")
            # Any link not yet answered with a yes may have been withdrawn or cut off since.
            current = ("COALESCE((SELECT link_hash FROM fresh_links f WHERE f.item_id=i.id "
                       "ORDER BY f.rowid DESC LIMIT 1), i.link_hash)")
            conn.execute(
                "INSERT INTO dead_links(link_hash, item_id, workspace_id, reason, cut_at) "
                f"SELECT {current}, id, workspace_id, 'restore', ? FROM items i "
                "WHERE sent_at IS NOT NULL AND status<>'approved' AND NOT EXISTS "
                f"(SELECT 1 FROM dead_links d WHERE d.link_hash={current})", (now,))
            conn.execute("UPDATE items SET status='withdrawn', closed_at=? "
                         "WHERE status='sent' AND expires_at > ?", (now, now))
    finally:
        conn.close()
    return names


def backup_now(cfg):
    data_dir = cfg["DATA_DIR"]
    os.umask(0o077)
    if not os.path.exists(db.path(data_dir)):
        raise SystemExit("no database to back up")
    target = os.path.join(_backup_dir(data_dir), f"{_stamp()}.db")
    cleanup(data_dir, cfg["BACKUP_DAYS"])  # first, so old throttle rows are not copied
    source = db.connect(db.path(data_dir))
    copy = sqlite3.connect(target)
    try:
        source.backup(copy)
        copy.execute("PRAGMA journal_mode=DELETE")  # one file to copy away
    finally:
        copy.close()
        source.close()
    return target


REPORT_COLUMNS = ["channel", "workspaces", "first_extra_sent", "first_approval", "first_billed",
                  "28_days_old", "active_week_4"]


def report_rows(data_dir):
    conn = db.connect(db.path(data_dir))
    try:
        return [tuple(row) for row in conn.execute(
            "SELECT channel, COUNT(*), COUNT(first_sent_at), COUNT(first_approval_at), "
            "COUNT(first_billed_at), SUM(created_at <= ?), "
            "SUM(created_at <= ? AND week4_active_at IS NOT NULL) "
            "FROM workspaces GROUP BY channel ORDER BY channel",
            (clock.now() - 28 * 86400, clock.now() - 28 * 86400))]
    finally:
        conn.close()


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

    @app.cli.command("after-restore")
    def after_restore_command():
        """Run once on a restored database, before starting the app."""
        names = after_restore(current_app.config["DATA_DIR"])
        click.echo("Everyone is signed out. Passwords, recovery codes and open links no longer work.")
        click.echo("After checking who is asking, run reset-owner for each:")
        for name in names:
            click.echo(f"  {name}")

    @app.cli.command("reset-owner")
    @click.argument("login_name")
    def reset_command(login_name):
        """Disable the password and print a new recovery code. Check who is asking first."""
        conn = db.connect(db.path(current_app.config["DATA_DIR"]))
        try:
            row = conn.execute("SELECT id FROM workspaces WHERE login_name=?",
                               (login_name.lower(),)).fetchone()
            if row is None:
                click.echo("no such login name", err=True)
                sys.exit(1)
            code = auth.new_recovery_code()
            with db.tx(conn):
                # The old password and code stop working now, not when the new code is used.
                conn.execute("UPDATE workspaces SET password_hash=?, recovery_hash=? WHERE id=?",
                             (auth.DISABLED, auth.recovery_digest(code), row["id"]))
                auth.end_all(conn, row["id"])
        finally:
            conn.close()
        click.echo(f"recovery code: {code}")

    @app.cli.command("report")
    def report_command():
        """Counts by sign-up channel. No names, no amounts."""
        rows = report_rows(current_app.config["DATA_DIR"])
        click.echo("\t".join(REPORT_COLUMNS))
        for row in rows:
            click.echo("\t".join(str(cell or 0) if i else str(cell) for i, cell in enumerate(row)))
        click.echo("Deleted workspaces are not counted.")
