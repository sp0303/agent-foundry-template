"""MongoDB storage with per-family in-memory SQLite execution."""
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app, g
from pymongo import MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError

MIGRATIONS = Path(__file__).parent / "migrations"
LEASE_SECONDS = 15
LEASE_RETRY = 0.025
LEASE_WAIT = 5.0
ID_OFFSET = 1_000_000
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

_clients = {}
_clients_lock = threading.Lock()
_cached_template = None
_template_lock = threading.Lock()


class Busy(Exception):
    """The family lease could not be taken or a save lost a race."""


class Missing(Exception):
    """The family document does not exist."""


class _Conn(sqlite3.Connection):
    """sqlite3.Connection subclass that allows family_id and rev attributes."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.family_id = None
        self.rev = None


def mongo(cfg=None):
    """The pymongo Database for this process and URL (created after fork)."""
    if cfg is None:
        cfg = current_app.config
    url = cfg["MONGO_URL"]
    key = (os.getpid(), url)
    with _clients_lock:
        client = _clients.get(key)
        if client is None:
            for old_key in [k for k in _clients if k[0] != key[0]]:
                _clients.pop(old_key, None)
            client = MongoClient(
                url,
                serverSelectionTimeoutMS=5000,
                w=1,
                journal=True,
            )
            _clients[key] = client
    return client[cfg["MONGO_DB"]]


def make_dirs(data_dir: str) -> None:
    for name in ("", "uploads", "tmp", "backups", "locks"):
        os.makedirs(os.path.join(data_dir, name), mode=0o700, exist_ok=True)


def migrations():
    found = {}
    for file in MIGRATIONS.glob("*.sql"):
        match = re.match(r"(\d+)_", file.name)
        if match:
            found[int(match.group(1))] = file
    return sorted(found.items())


def latest_version():
    return migrations()[-1][0]


def version(database=None):
    """Schema version in MongoDB, or 0 when empty."""
    database = database if database is not None else mongo()
    doc = database["meta"].find_one({"_id": "schema"}, {"version": 1})
    return int(doc["version"]) if doc and "version" in doc else 0


def _table_columns(conn):
    tables = {}
    for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY rowid"
    ):
        name = row["name"]
        tables[name] = [col["name"] for col in conn.execute(f'PRAGMA table_info("{name}")')]
    return tables


def _build_template(max_version=None):
    """Build (serialized_db_without_triggers, trigger_sql_list, table_columns)."""
    selected = [(n, f) for n, f in migrations() if max_version is None or n <= max_version]
    if not selected:
        raise ValueError(f"no migrations for version {max_version}")
    conn = sqlite3.connect(":memory:", isolation_level=None)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA recursive_triggers=ON")
        for _num, file in selected:
            # Each file carries its own BEGIN, user_version and COMMIT.
            conn.executescript(file.read_text(encoding="utf-8"))
        trigger_rows = conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND sql IS NOT NULL ORDER BY rowid"
        ).fetchall()
        triggers = [row["sql"] for row in trigger_rows]
        for row in trigger_rows:
            conn.execute(f'DROP TRIGGER IF EXISTS "{row["name"]}"')
        tables = _table_columns(conn)
        return conn.serialize(), triggers, tables
    finally:
        conn.close()


def _template():
    global _cached_template
    if _cached_template is None:
        with _template_lock:
            if _cached_template is None:
                _cached_template = _build_template()
    return _cached_template


def _insert_rows(conn, table, cols, rows):
    if not rows:
        return
    col_sql = ",".join(f'"{c}"' for c in cols)
    marks = ",".join("?" * len(cols))
    sql = f'INSERT INTO "{table}"({col_sql}) VALUES ({marks})'
    conn.executemany(sql, ([row.get(c) for c in cols] for row in rows))


def _restore_seq(conn, seq_map):
    for name, value in (seq_map or {}).items():
        cur = conn.execute("UPDATE sqlite_sequence SET seq=? WHERE name=?", (value, name))
        if cur.rowcount == 0:
            conn.execute("INSERT INTO sqlite_sequence(name, seq) VALUES (?, ?)", (name, value))


def _fill_conn(conn, doc, blob, triggers, tables):
    if conn.in_transaction:
        conn.execute("ROLLBACK")
    conn.execute("PRAGMA query_only=OFF")
    conn.deserialize(blob)
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("PRAGMA recursive_triggers=OFF")
    doc_tables = doc.get("tables") or {}
    for table, cols in tables.items():
        _insert_rows(conn, table, cols, doc_tables.get(table) or [])
    _restore_seq(conn, doc.get("seq"))
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA recursive_triggers=ON")
    if conn.execute("PRAGMA foreign_key_check").fetchall():
        raise RuntimeError(f"foreign key check failed for family {doc.get('_id')}")
    for sql in triggers:
        conn.execute(sql)


def _dump(conn, family_id, rev, schema_version, tables=None):
    table_names = list(tables) if tables is not None else list(_table_columns(conn))
    dumped = {}
    for table in table_names:
        dumped[table] = [
            dict(row) for row in conn.execute(f'SELECT * FROM "{table}" ORDER BY rowid')
        ]
    seq = {
        row["name"]: row["seq"]
        for row in conn.execute("SELECT name, seq FROM sqlite_sequence")
    }
    return {
        "_id": family_id,
        "rev": rev,
        "schema": schema_version,
        "tables": dumped,
        "seq": seq,
    }


class Memory:
    """In-memory SQLite database holding one family's rows."""

    def __init__(self, doc):
        self.conn = sqlite3.connect(":memory:", isolation_level=None, factory=_Conn)
        self.conn.row_factory = sqlite3.Row
        self.family_id = None
        self.rev = None
        self.schema_version = latest_version()
        self.stale = False
        self.fill(doc)

    def fill(self, doc):
        blob, triggers, tables = _template()
        _fill_conn(self.conn, doc, blob, triggers, tables)
        self.conn.execute("PRAGMA query_only=ON")
        self.family_id = doc["_id"]
        self.rev = doc["rev"]
        self.schema_version = doc.get("schema", latest_version())
        self.conn.family_id = self.family_id
        self.conn.rev = self.rev
        self.stale = False

    def close(self):
        self.conn.close()


def load(family_id, database=None):
    """Load a family into a Memory instance, or None if missing."""
    database = database if database is not None else mongo()
    doc = database["families"].find_one({"_id": family_id})
    return Memory(doc) if doc is not None else None


def open(family_id):
    """Open this request's connection for family_id and keep it in g; None if missing."""
    current = g.get("_memory")
    if current is not None and current.family_id == family_id and not current.stale:
        return current.conn
    if current is not None:
        current.close()
        g.pop("_memory", None)
    mem = load(family_id)
    if mem is None:
        return None
    g._memory = mem
    return mem.conn


def get():
    """The connection opened by open(); RuntimeError if there is none."""
    mem = g.get("_memory")
    if mem is None:
        raise RuntimeError("no family database is open for this request")
    if mem.stale:
        doc = mongo()["families"].find_one({"_id": mem.family_id})
        if doc is None:
            raise Missing(f"family {mem.family_id} not found")
        mem.fill(doc)
    return mem.conn


def close(_error=None):
    mem = g.pop("_memory", None)
    if mem is not None:
        mem.close()


def _take_lease(database, family_id):
    token = secrets.token_hex(16)
    deadline = time.monotonic() + LEASE_WAIT
    col = database["families"]
    while True:
        doc = col.find_one_and_update(
            {
                "_id": family_id,
                "$expr": {
                    "$lte": [
                        {"$ifNull": ["$lease.until", _EPOCH]},
                        "$$NOW",
                    ]
                },
            },
            [
                {
                    "$set": {
                        "lease": {
                            "token": token,
                            "until": {"$add": ["$$NOW", LEASE_SECONDS * 1000]},
                        }
                    }
                }
            ],
            return_document=ReturnDocument.AFTER,
        )
        if doc is not None:
            return token, doc
        if col.find_one({"_id": family_id}, {"_id": 1}) is None:
            raise Missing(f"family {family_id} not found")
        if time.monotonic() >= deadline:
            raise Busy(f"family {family_id} is busy")
        time.sleep(LEASE_RETRY)


def _release_lease(database, family_id, token):
    database["families"].update_one(
        {"_id": family_id, "lease.token": token},
        {"$unset": {"lease": ""}},
    )


@contextmanager
def hold(family_id, database=None):
    """Take and release a family lease without loading SQLite."""
    database = database if database is not None else mongo()
    token, _doc = _take_lease(database, family_id)
    try:
        yield token
    finally:
        _release_lease(database, family_id, token)


def _save_or_delete(database, mem, token, old_rev):
    fid = mem.family_id
    conn = mem.conn
    fam_row = conn.execute("SELECT id FROM families WHERE id=?", (fid,)).fetchone()
    if fam_row is None:
        database["sessions"].delete_many({"family_id": fid})
        result = database["families"].delete_one(
            {"_id": fid, "rev": old_rev, "lease.token": token}
        )
        if result.deleted_count != 1:
            mem.stale = True
            raise Busy(f"family {fid} changed during delete")
        conn.execute("COMMIT")
        mem.stale = True
        return
    _blob, _triggers, tables = _template()
    new_doc = _dump(conn, fid, old_rev + 1, mem.schema_version, tables=tables)
    result = database["families"].replace_one(
        {"_id": fid, "rev": old_rev, "lease.token": token},
        new_doc,
    )
    if result.matched_count != 1:
        mem.stale = True
        raise Busy(f"family {fid} changed during save")
    conn.execute("COMMIT")
    mem.rev = old_rev + 1
    conn.rev = old_rev + 1


def _resolve_memory(family_id):
    req_mem = g.get("_memory") if g else None
    if family_id is None:
        if req_mem is None:
            raise RuntimeError("no family database is open for this request")
        return req_mem.family_id, req_mem, False
    if req_mem is not None and req_mem.family_id == family_id:
        return family_id, req_mem, False
    return family_id, None, True


@contextmanager
def tx(family_id=None, database=None, write=True):
    """Run a read or leased write transaction against one family."""
    database = database if database is not None else mongo()
    fid, mem, temporary = _resolve_memory(family_id)
    if not write:
        if mem is None:
            mem = load(fid, database=database)
            if mem is None:
                raise Missing(f"family {fid} not found")
        elif mem.stale:
            doc = database["families"].find_one({"_id": fid})
            if doc is None:
                raise Missing(f"family {fid} not found")
            mem.fill(doc)
        conn = mem.conn
        try:
            conn.execute("BEGIN")
            try:
                yield conn
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
            else:
                conn.execute("COMMIT")
        finally:
            if temporary:
                mem.close()
        return

    token, doc = _take_lease(database, fid)
    released = False
    try:
        if mem is None:
            mem = Memory(doc)
        elif mem.stale or doc["rev"] != mem.rev:
            mem.fill(doc)
        old_rev = mem.rev
        conn = mem.conn
        conn.execute("PRAGMA query_only=OFF")
        before = conn.total_changes
        conn.execute("BEGIN")
        try:
            yield conn
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        else:
            if conn.total_changes != before:
                try:
                    _save_or_delete(database, mem, token, old_rev)
                except BaseException:
                    if conn.in_transaction:
                        conn.execute("ROLLBACK")
                    raise
                else:
                    released = True
            else:
                conn.execute("COMMIT")
        finally:
            conn.execute("PRAGMA query_only=ON")
    finally:
        if not released:
            _release_lease(database, fid, token)
        if temporary and mem is not None:
            mem.close()


def _next_family_id(database):
    doc = database["meta"].find_one_and_update(
        {"_id": "family_id"},
        {"$inc": {"value": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return int(doc["value"])


def _id_tables(conn):
    return [
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
            "AND name != 'families' AND sql LIKE '%AUTOINCREMENT%'"
        )
    ]


def create_family(family_values, owner_values, database=None):
    """Create a family and its owner in one save. Returns (family_id, user_id), or None if google_sub exists."""
    database = database if database is not None else mongo()
    if database["families"].find_one({"tables.users.google_sub": owner_values["google_sub"]}, {"_id": 1}):
        return None
    fid = _next_family_id(database)
    blob, triggers, tables = _template()
    conn = sqlite3.connect(":memory:", isolation_level=None, factory=_Conn)
    try:
        conn.row_factory = sqlite3.Row
        conn.deserialize(blob)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA recursive_triggers=ON")
        for sql in triggers:
            conn.execute(sql)
        fam_row = {**family_values, "id": fid}
        fam_cols = list(fam_row.keys())
        conn.execute(
            f'INSERT INTO families({",".join(f"{c}" for c in fam_cols)}) '
            f'VALUES ({",".join("?" * len(fam_cols))})',
            tuple(fam_row[c] for c in fam_cols),
        )
        base = fid * ID_OFFSET
        _restore_seq(conn, {name: base for name in _id_tables(conn)})
        owner_row = {**owner_values, "family_id": fid}
        owner_cols = list(owner_row.keys())
        user_id = conn.execute(
            f'INSERT INTO users({",".join(f"{c}" for c in owner_cols)}) '
            f'VALUES ({",".join("?" * len(owner_cols))})',
            tuple(owner_row[c] for c in owner_cols),
        ).lastrowid
        doc = _dump(conn, fid, rev=1, schema_version=latest_version(), tables=tables)
    finally:
        conn.close()
    try:
        database["families"].insert_one(doc)
    except DuplicateKeyError:
        return None
    return (fid, user_id)


def by_sub(sub, database=None):
    """Return (family_id, user_row) for google_sub, or None."""
    database = database if database is not None else mongo()
    doc = database["families"].find_one(
        {"tables.users.google_sub": sub},
        {"_id": 1, "tables.users": 1},
    )
    if not doc:
        return None
    for user in (doc.get("tables") or {}).get("users") or []:
        if user.get("google_sub") == sub:
            return (doc["_id"], user)
    return None


def by_invite(token_hash, database=None):
    """Return family_id for invite token_hash, or None."""
    database = database if database is not None else mongo()
    doc = database["families"].find_one(
        {"tables.invites.token_hash": token_hash},
        {"_id": 1},
    )
    return doc["_id"] if doc else None


def each_family(database=None):
    """Yield every family id in ascending order."""
    database = database if database is not None else mongo()
    for doc in database["families"].find({}, {"_id": 1}).sort("_id", 1):
        yield doc["_id"]


def healthy():
    """MongoDB answers and the schema version matches this code."""
    try:
        database = mongo()
        database.command("ping")
        return version(database) == latest_version()
    except Exception:
        return False


def _drop_old_login_index(database):
    for name, info in database["families"].index_information().items():
        if info.get("key") == [("tables.users.login_name", 1)]:
            database["families"].drop_index(name)


def ensure_indexes(database):
    _drop_old_login_index(database)
    database["families"].create_index("tables.users.google_sub", unique=True)
    database["families"].create_index(
        "tables.invites.token_hash",
        unique=True,
        partialFilterExpression={"tables.invites.token_hash": {"$exists": True}},
    )
    database["sessions"].create_index("user_id")
    database["sessions"].create_index("family_id")
    database["pending_logins"].create_index("expires_at")
    database["blocked"].create_index("subs")
    database["admin_log"].create_index([("owner_id", 1), ("at", -1)])
    database["admin_log"].create_index("at")
    database["chats"].create_index("updated_at")
    database["helper_cards"].create_index("created_at")
    database["helper_photos"].create_index("created_at")
    database["ai_grants"].create_index("started_at")


def _upgrade_doc(doc, target_version):
    old_ver = doc.get("schema", 0)
    if not isinstance(old_ver, int) or old_ver < 1:
        raise RuntimeError(f"family {doc.get('_id')} has invalid schema version {old_ver}")
    blob, triggers, tables = _build_template(max_version=old_ver)
    pending = [(n, f) for n, f in migrations() if old_ver < n <= target_version]
    conn = sqlite3.connect(":memory:", isolation_level=None)
    try:
        conn.row_factory = sqlite3.Row
        _fill_conn(conn, doc, blob, triggers, tables)
        conn.execute("PRAGMA foreign_keys=OFF")
        for _num, file in pending:
            conn.executescript(file.read_text(encoding="utf-8"))
        conn.execute("PRAGMA foreign_keys=ON")
        if conn.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError(f"foreign key check failed after migrating family {doc.get('_id')}")
        return _dump(conn, doc["_id"], doc["rev"] + 1, target_version)
    finally:
        conn.close()


def migrate(cfg):
    """Create indexes and upgrade any older family documents (backing up first)."""
    global _cached_template
    database = mongo(cfg)
    latest = latest_version()
    current = version(database)
    if current > latest:
        raise SystemExit("smriticare: the database is newer than this version of the app")
    newer = database["families"].find_one({"schema": {"$gt": latest}}, {"_id": 1})
    if newer is not None:
        raise SystemExit("smriticare: the database is newer than this version of the app")
    new_template = _build_template()
    _drop_old_login_index(database)
    database["meta"].update_one(
        {"_id": "family_id"},
        {"$setOnInsert": {"value": 0}},
        upsert=True,
    )
    outdated = [
        doc["_id"]
        for doc in database["families"].find(
            {"$or": [{"schema": {"$lt": latest}}, {"schema": {"$exists": False}}]},
            {"_id": 1},
        ).sort("_id", 1)
    ]
    if outdated:
        from . import cli
        cli.backup_now(
            cfg,
            cleanup_first=False,
            filename=f"before-migration-{cli._stamp()}.jsonl.gz",
        )
        for fid in outdated:
            with hold(fid, database=database) as token:
                doc = database["families"].find_one({"_id": fid})
                if doc is None or doc.get("schema", 0) >= latest:
                    continue
                new_doc = _upgrade_doc(doc, latest)
                result = database["families"].replace_one(
                    {"_id": fid, "rev": doc["rev"], "lease.token": token},
                    new_doc,
                )
                if result.matched_count != 1:
                    raise Busy(f"family {fid} changed during migration")
    ensure_indexes(database)
    database["meta"].replace_one(
        {"_id": "schema"},
        {"_id": "schema", "version": latest},
        upsert=True,
    )
    with _template_lock:
        _cached_template = new_template
    return version(database)
