"""SQLite connections, transactions and migrations."""
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

MIGRATIONS = Path(__file__).parent / "migrations"


def database_path(data_dir: str) -> str:
    return os.path.join(data_dir, "smriticare.db")


def connect(data_dir: str) -> sqlite3.Connection:
    conn = sqlite3.connect(database_path(data_dir), isolation_level=None, timeout=5)
    conn.row_factory = sqlite3.Row
    for pragma in ("foreign_keys=ON", "busy_timeout=5000", "journal_mode=WAL",
                   "synchronous=FULL", "secure_delete=ON"):
        conn.execute(f"PRAGMA {pragma}")
    return conn


@contextmanager
def tx(conn: sqlite3.Connection, mode: str = "IMMEDIATE"):
    conn.execute(f"BEGIN {mode}")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def migration_files() -> list[tuple[int, Path]]:
    return sorted((int(path.name.split("_")[0]), path) for path in MIGRATIONS.glob("*.sql"))


def code_version() -> int:
    return migration_files()[-1][0]


def schema_version(data_dir: str) -> int:
    if not os.path.exists(database_path(data_dir)):
        return 0
    conn = connect(data_dir)
    try:
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()


def make_dirs(data_dir: str) -> None:
    for name in ("", "uploads", "tmp", "backups", "locks"):
        os.makedirs(os.path.join(data_dir, name), mode=0o700, exist_ok=True)


def migrate(data_dir: str) -> None:
    make_dirs(data_dir)
    conn = connect(data_dir)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > code_version():
            raise SystemExit("smriticare: the database is newer than this version of the app")
        pending = [(n, path) for n, path in migration_files() if n > version]
        if pending and version:
            stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
            conn.execute("VACUUM INTO ?", (os.path.join(data_dir, "backups", f"pre-{version}-{stamp}.db"),))
        for _, path in pending:
            try:
                conn.executescript(path.read_text(encoding="utf-8"))
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
    finally:
        conn.close()
