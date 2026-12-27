import os
import re
import sqlite3
import sys
import threading
import time
import uuid
from collections import Counter
from contextlib import ExitStack, contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from pymongo import MongoClient
from pymongo.errors import PyMongoError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import clock, create_app, db, google  # noqa: E402
from app.cli import initialise  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
TEST_MONGO_URL = os.environ.get("TEST_MONGO_URL", "mongodb://127.0.0.1:27117")
TEST_GOOGLE_CLIENT_ID = "test-client-id.apps.googleusercontent.com"
_SHARED_CLIENT = None

# Deterministic-per-process RSA keypair for signing test Google ID tokens.
_TEST_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_TEST_PUBLIC_KEY = _TEST_PRIVATE_KEY.public_key()
_OTHER_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def make_id_token(
    sub="sub-kite",
    email="kite@example.com",
    name="Kite Owner",
    nonce="",
    aud=TEST_GOOGLE_CLIENT_ID,
    iss="https://accounts.google.com",
    email_verified=True,
    exp=None,
    alg="RS256",
    key=None,
    extra=None,
):
    now = int(time.time())
    payload = {
        "sub": sub,
        "email": email,
        "name": name,
        "aud": aud,
        "iss": iss,
        "email_verified": email_verified,
        "iat": now,
        "exp": now + 300 if exp is None else exp,
    }
    if nonce is not None:
        payload["nonce"] = nonce
    if extra:
        payload.update(extra)
    signing = _TEST_PRIVATE_KEY if key is None else key
    if alg == "none":
        return jwt.encode(payload, key="", algorithm="none")
    if alg == "HS256":
        return jwt.encode(payload, key="shared-secret", algorithm="HS256")
    return jwt.encode(payload, key=signing, algorithm=alg, headers={"kid": "test-kid"})


def mongo_client_shared():
    global _SHARED_CLIENT
    if _SHARED_CLIENT is None:
        _SHARED_CLIENT = MongoClient(
            TEST_MONGO_URL,
            serverSelectionTimeoutMS=5000,
            w=1,
            journal=True,
        )
    return _SHARED_CLIENT


@pytest.fixture(scope="session")
def mongo_client():
    client = mongo_client_shared()
    try:
        client.admin.command("ping")
    except PyMongoError as exc:
        pytest.fail(f"MongoDB did not answer at {TEST_MONGO_URL}: {exc}")
    return client


class Clock:
    def __init__(self):
        self.at = ist(2026, 6, 20, 10, 0)

    def __call__(self):
        return self.at

    def set(self, *parts):
        self.at = ist(*parts)

    def forward(self, seconds=0, days=0):
        self.at += seconds + days * 86400


def ist(year, month, day, hour=0, minute=0, second=0):
    return int(datetime(year, month, day, hour, minute, second, tzinfo=IST).timestamp())


@pytest.fixture(autouse=True)
def fake_clock(monkeypatch):
    fake = Clock()
    monkeypatch.setattr(clock, "now", fake)
    return fake


@pytest.fixture(autouse=True)
def fake_google_key(monkeypatch):
    monkeypatch.setattr(google, "signing_key", lambda _credential: _TEST_PUBLIC_KEY)


@pytest.fixture
def make_app(tmp_path, mongo_client):
    run = uuid.uuid4().hex[:12]
    used = set()

    def db_name(folder):
        slug = re.sub(r"[^a-zA-Z0-9_-]", "_", str(folder))
        return f"vd_t_{run}_{slug}"[:63]

    def make(folder="data", **config):
        name = config.pop("MONGO_DB", db_name(folder))
        used.add(name)
        app = create_app({
            "DATA_DIR": str(tmp_path / folder),
            "MONGO_URL": TEST_MONGO_URL,
            "MONGO_DB": name,
            "GOOGLE_CLIENT_ID": TEST_GOOGLE_CLIENT_ID,
            "OPERATOR_NAME": "Op",
            "OPERATOR_CONTACT": "op@example.com",
            **config,
        })
        app.testing = True
        initialise(app.config)
        return app

    yield make
    for name in used:
        mongo_client.drop_database(name)


@pytest.fixture
def app(make_app):
    return make_app()


def _build_schema_without_triggers(conn):
    for _num, file in db.migrations():
        conn.executescript(file.read_text(encoding="utf-8"))
    triggers = [
        (name, sql)
        for name, sql in conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND sql IS NOT NULL"
        ).fetchall()
    ]
    for name, _sql in triggers:
        conn.execute(f"DROP TRIGGER IF EXISTS {name}")
    # Plain helper tables standing in for MongoDB collections.
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sessions ("
        "token_hash TEXT PRIMARY KEY, workspace_id INTEGER, email TEXT, csrf_token TEXT, "
        "flash TEXT, created_at INTEGER, last_seen_at INTEGER)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS attempts (key TEXT NOT NULL, at INTEGER NOT NULL)"
    )
    return [sql for _name, sql in triggers]


@contextmanager
def whole(app, write=False):
    """One in-memory sqlite3 connection with the full schema, all workspaces, sessions
    and attempts. With write=True, saves changes back to MongoDB."""
    mdb = db.mongo(app.config)
    conn = sqlite3.connect(":memory:", isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        triggers = _build_schema_without_triggers(conn)
        conn.execute("PRAGMA foreign_keys=OFF")

        orig_docs = {doc["_id"]: doc for doc in mdb.workspaces.find({})}
        ws_tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' "
                "AND name NOT IN ('sessions', 'attempts')"
            ).fetchall()
        ]
        max_seq = {}
        for wid in sorted(orig_docs):
            doc = orig_docs[wid]
            tables = doc.get("tables", {})
            for table in ws_tables:
                for row in tables.get(table, []):
                    cols = list(row.keys())
                    marks = ",".join("?" * len(cols))
                    conn.execute(
                        f"INSERT INTO {table}({','.join(cols)}) VALUES ({marks})",
                        tuple(row[c] for c in cols),
                    )
            for name, val in doc.get("seq", {}).items():
                if val > max_seq.get(name, 0):
                    max_seq[name] = val

        has_seq = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sqlite_sequence'"
        ).fetchone()
        if has_seq and max_seq:
            conn.execute("DELETE FROM sqlite_sequence")
            for name, val in max_seq.items():
                conn.execute("INSERT INTO sqlite_sequence(name, seq) VALUES (?, ?)", (name, val))

        orig_sessions = {d["_id"]: d for d in mdb.sessions.find({})}
        for token_hash, s in orig_sessions.items():
            conn.execute(
                "INSERT INTO sessions(token_hash, workspace_id, email, csrf_token, flash, created_at, last_seen_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (token_hash, s["workspace_id"], s.get("email"), s["csrf_token"], s.get("flash"),
                 s["created_at"], s["last_seen_at"]),
            )

        orig_attempts = []
        for t in mdb.throttle.find({}):
            for hit in t.get("hits", []):
                orig_attempts.append((t["_id"], hit["at"]))
                conn.execute("INSERT INTO attempts(key, at) VALUES (?, ?)", (t["_id"], hit["at"]))

        for sql in triggers:
            conn.execute(sql)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA recursive_triggers=ON")

        yield conn

        if write:
            current_wids = {r[0] for r in conn.execute("SELECT id FROM workspaces").fetchall()}
            for wid, doc in orig_docs.items():
                if wid not in current_wids:
                    mdb.workspaces.delete_one({"_id": wid})
                    mdb.sessions.delete_many({"workspace_id": wid})
                    continue
                new_tables = {}
                for table in ws_tables:
                    if table == "workspaces":
                        rows = conn.execute(
                            "SELECT * FROM workspaces WHERE id=?", (wid,)
                        ).fetchall()
                    else:
                        rows = conn.execute(
                            f"SELECT * FROM {table} WHERE workspace_id=? ORDER BY rowid", (wid,)
                        ).fetchall()
                    new_tables[table] = [dict(r) for r in rows]
                new_sub = new_tables["workspaces"][0]["google_sub"]
                new_seq = dict(doc.get("seq", {}))
                for table in ws_tables:
                    if table in new_seq:
                        vals = [r["id"] for r in new_tables[table] if "id" in r and r["id"] is not None]
                        if vals:
                            new_seq[table] = max(new_seq[table], max(vals))
                if (new_tables != doc.get("tables", {})
                        or new_sub != doc.get("google_sub")
                        or new_seq != doc.get("seq", {})):
                    updated = {
                        "_id": wid,
                        "rev": doc["rev"] + 1,
                        "schema": doc["schema"],
                        "google_sub": new_sub,
                        "tables": new_tables,
                        "seq": new_seq,
                    }
                    mdb.workspaces.replace_one({"_id": wid}, updated)

            for wid in current_wids - set(orig_docs):
                new_tables = {}
                for table in ws_tables:
                    if table == "workspaces":
                        rows = conn.execute(
                            "SELECT * FROM workspaces WHERE id=?", (wid,)
                        ).fetchall()
                    else:
                        rows = conn.execute(
                            f"SELECT * FROM {table} WHERE workspace_id=? ORDER BY rowid", (wid,)
                        ).fetchall()
                    new_tables[table] = [dict(r) for r in rows]
                new_seq = {}
                for table in ("clients", "projects", "items", "questions", "billings"):
                    if table in new_tables:
                        vals = [r["id"] for r in new_tables[table] if "id" in r and r["id"] is not None]
                        new_seq[table] = max(vals, default=wid * 1_000_000)
                mdb.workspaces.insert_one({
                    "_id": wid,
                    "rev": 1,
                    "schema": db.latest_version(),
                    "google_sub": new_tables["workspaces"][0]["google_sub"],
                    "tables": new_tables,
                    "seq": new_seq,
                })

            cur_sessions = {}
            for r in conn.execute("SELECT * FROM sessions").fetchall():
                d = dict(r)
                tid = d.pop("token_hash")
                cur_sessions[tid] = {"_id": tid, **d}
            for tid in set(orig_sessions) - set(cur_sessions):
                mdb.sessions.delete_one({"_id": tid})
            for tid, doc in cur_sessions.items():
                if orig_sessions.get(tid) != doc:
                    mdb.sessions.replace_one({"_id": tid}, doc, upsert=True)

            cur_attempts = [(r[0], r[1]) for r in conn.execute("SELECT key, at FROM attempts").fetchall()]
            if Counter(cur_attempts) != Counter(orig_attempts):
                by_key = {}
                for key, at in cur_attempts:
                    by_key.setdefault(key, []).append(at)
                orig_keys = {k for k, _ in orig_attempts}
                for key in orig_keys - set(by_key):
                    mdb.throttle.delete_one({"_id": key})
                for key, ats in by_key.items():
                    orig_ats = [a for k, a in orig_attempts if k == key]
                    if Counter(ats) != Counter(orig_ats):
                        hits = [{"id": i + 1, "at": at} for i, at in enumerate(ats)]
                        mdb.throttle.replace_one(
                            {"_id": key},
                            {"_id": key, "hits": hits, "last": len(hits)},
                            upsert=True,
                        )
    finally:
        conn.close()


def csrf_in(html):
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def nonce_in(html):
    return re.search(r'name="nonce" value="([^"]+)"', html).group(1)


def shown_in(html):
    return re.search(r'name="shown" value="([0-9a-f]{64})"', html).group(1)


def text_of(response):
    """Visible text with tags removed and spaces collapsed."""
    html = response if isinstance(response, str) else response.get_data(as_text=True)
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S)
    html = re.sub(r"</?(strong|b|em)\b[^>]*>", "", html)
    text = re.sub(r"<[^>]+>", " ", html)
    for entity, char in (("&#39;", "'"), ("&#34;", '"'), ("&lt;", "<"), ("&gt;", ">"),
                         ("&amp;", "&"), ("\u00a0", " ")):
        text = text.replace(entity, char)
    return re.sub(r"\s+", " ", text)


class Owner:
    """A signed-in business driving the app over HTTP using Google Sign-In."""

    def __init__(self, app, login=None, business="Kite Studio", sub=None, email=None, name="Owner"):
        self.app = app
        if sub is None:
            sub = f"sub-{login}" if login else "sub-kite"
        self.sub = sub
        self.login = login or sub
        self.email = email or f"{sub}@example.com"
        self.name = name
        self.business = business
        self.web = app.test_client()
        html = self.web.get("/login").get_data(as_text=True)
        csrf = csrf_in(html)
        nonce = nonce_in(html)
        token = make_id_token(sub=self.sub, email=self.email, name=self.name, nonce=nonce)
        response = self.web.post("/login", data={
            "csrf": csrf, "nonce": nonce, "credential": token,
        })
        assert response.status_code == 303, text_of(response)
        self.ok(self.post("/setup", {"business_name": business, "phone": "98000 00000",
                                     "gst_mode": "excluding"}))

    def fresh_google(self, path="/settings/delete"):
        """Fetch a nonce from path and return (nonce, signed credential) for this owner."""
        html = self.web.get(path).get_data(as_text=True)
        nonce = nonce_in(html)
        return nonce, make_id_token(sub=self.sub, email=self.email, name=self.name, nonce=nonce)

    def anon_csrf(self, path):
        return csrf_in(self.web.get(path).get_data(as_text=True))

    def csrf(self):
        return csrf_in(self.web.get("/setup").get_data(as_text=True))

    def get(self, path, **kw):
        return self.web.get(path, **kw)

    def text(self, path):
        response = self.web.get(path)
        assert response.status_code == 200, (path, response.status_code)
        return text_of(response)

    def post(self, path, data=None, **kw):
        return self.web.post(path, data={"csrf": self.csrf(), **(data or {})}, **kw)

    @staticmethod
    def ok(response):
        assert response.status_code in (200, 303), (response.status_code, text_of(response))
        return response

    def one(self, sql, *params):
        with whole(self.app) as conn:
            row = conn.execute(sql, params).fetchone()
            return None if row is None else (row[0] if len(row) == 1 else dict(row))

    @property
    def id(self):
        return self.one("SELECT id FROM workspaces WHERE google_sub=?", self.sub)

    def client(self, name="Sharma Foods", contact="Neha", phone="98111 11111", email=""):
        response = self.ok(self.post("/clients/new", {
            "name": name, "contact": contact, "phone": phone, "email": email}))
        return int(response.location.rsplit("/", 1)[1])

    def project(self, title="Sharma website", price="50000", client_id=None, **fields):
        client_id = client_id or self.client()
        response = self.ok(self.post(f"/clients/{client_id}/projects/new",
                                     {"title": title, "agreed_price": price, **fields}))
        return int(response.location.rsplit("/", 1)[1])

    def extra(self, project_id, title="One more landing page", price="4000", do="send", **fields):
        response = self.post("/extras/new", {"project": str(project_id), "title": title,
                                             "price": price, "do": do, **fields})
        assert response.status_code == 303, text_of(response)
        return int(re.search(r"/items/(\d+)", response.location).group(1))

    def noted(self, project_id, title="Logo tweak", price="2000", **fields):
        response = self.post("/extras/noted/new", {
            "project": str(project_id), "title": title, "price": price,
            "agreed_on": clock.today().isoformat(), **fields})
        assert response.status_code == 303, text_of(response)
        return int(re.search(r"/items/(\d+)", response.location).group(1))

    def link(self, item_id):
        html = self.web.get(f"/items/{item_id}/share").get_data(as_text=True)
        return re.search(r'value="http://localhost:8000[^"]*?(/c/[a-z2-7]{26})"', html).group(1)

    def undo(self, item_id, data=None, **kw):
        """Press "Undo billed" on an item: its own billing, or else its note's."""
        named = self.one("SELECT id FROM billings WHERE item_id=? OR item_id="
                         "(SELECT confirms_id FROM items WHERE id=?) "
                         "ORDER BY item_id<>? LIMIT 1", item_id, item_id, item_id)
        return self.post(f"/items/{item_id}/unbilled", {"billing": str(named), **(data or {})}, **kw)

    def status(self, item_id):
        return self.one("SELECT status FROM items WHERE id=?", item_id)


class Visitor:
    """The client: a browser with no account."""

    def __init__(self, app, link):
        self.web = app.test_client()
        self.link = link

    def open(self, query=""):
        return self.web.get(self.link + query)

    def text(self):
        response = self.open()
        assert response.status_code == 200
        return text_of(response)

    def shown(self):
        return shown_in(self.open().get_data(as_text=True))

    def approve(self, name="Neha Sharma", shown=None, **kw):
        data = {"name": name, "shown": shown if shown is not None else self.shown()}
        return self.web.post(self.link + "/approve", data=data, **kw)

    def decline(self, reason="", **kw):
        return self.web.post(self.link + "/decline", data={"reason": reason}, **kw)

    def ask(self, text, **kw):
        return self.web.post(self.link + "/question", data={"text": text}, **kw)


@pytest.fixture
def owner(app):
    return Owner(app)


def visit(owner, item_id):
    return Visitor(owner.app, owner.link(item_id))


def approve_extra(owner, project_id, name="Neha Sharma", **kw):
    item = owner.extra(project_id, **kw)
    assert visit(owner, item).approve(name).status_code == 303
    return item


def dump(app, workspace_id):
    """Every row of one workspace, to prove nothing changed."""
    with whole(app) as conn:
        tables = ["clients", "projects", "items", "approvals", "questions", "billings",
                  "set_asides"]
        data = {t: [tuple(r) for r in conn.execute(
            f"SELECT * FROM {t} WHERE workspace_id=? ORDER BY 1", (workspace_id,))] for t in tables}
        data["workspaces"] = [tuple(r) for r in conn.execute(
            "SELECT * FROM workspaces WHERE id=?", (workspace_id,))]
        return data


def race(app, *calls):
    """Run calls in threads that all reach the workspace lease before any may take it."""
    mdb = db.mongo(app.config)
    wids = list(db.each_workspace(mdb))
    results = [None] * len(calls)

    def run(index, call):
        results[index] = call()

    threads = [threading.Thread(target=run, args=(i, c)) for i, c in enumerate(calls)]
    with ExitStack() as stack:
        for wid in wids:
            stack.enter_context(db.hold(wid, mdb))
        for thread in threads:
            thread.start()
        threads[0].join(0.15)
        assert all(t.is_alive() for t in threads), "a call did not wait for the lease"
    for thread in threads:
        thread.join(10)
    return results
