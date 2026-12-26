"""SQLite connections, transactions and migrations."""
import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from flask import current_app, g

MIGRATIONS = Path(__file__).parent / "migrations"


def path(data_dir):
    return os.path.join(data_dir, "data.db")


def connect(file):
    conn = sqlite3.connect(file, isolation_level=None, timeout=5)
    conn.row_factory = sqlite3.Row
    for pragma in ("foreign_keys=ON", "recursive_triggers=ON", "busy_timeout=5000",
                   "journal_mode=WAL", "synchronous=FULL", "secure_delete=ON"):
        conn.execute("PRAGMA " + pragma)
    return conn


def get():
    """One connection per request."""
    if "db" not in g:
        g.db = connect(path(current_app.config["DATA_DIR"]))
    return g.db


def close(_error=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


@contextmanager
def tx(conn=None, write=True):
    """BEGIN IMMEDIATE for writes, so the state read inside cannot change underneath."""
    conn = conn if conn is not None else get()
    conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def healthy():
    """The database answers and matches this code."""
    try:
        conn = get()
        conn.execute("SELECT 1")
        return version(conn) == latest_version()
    except Exception:
        return False


def migrations():
    found = {}
    for file in MIGRATIONS.glob("*.sql"):
        match = re.match(r"(\d+)_", file.name)
        if match:
            found[int(match.group(1))] = file
    return sorted(found.items())


def latest_version():
    return migrations()[-1][0]


def version(conn):
    return conn.execute("PRAGMA user_version").fetchone()[0]


def migrate(data_dir, backup_name):
    """Apply missing migrations. An existing database is copied first."""
    conn = connect(path(data_dir))
    try:
        current = version(conn)
        if current > latest_version():
            raise SystemExit("database is newer than this version of the app")
        pending = [(n, f) for n, f in migrations() if n > current]
        if current and pending:
            os.makedirs(os.path.join(data_dir, "backups"), mode=0o700, exist_ok=True)
            conn.execute("VACUUM INTO ?", (os.path.join(data_dir, "backups", backup_name),))
        for _number, file in pending:
            # Each file carries its own BEGIN, user_version and COMMIT.
            conn.executescript(file.read_text(encoding="utf-8"))
        return version(conn)
    finally:
        conn.close()
