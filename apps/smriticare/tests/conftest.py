"""A temporary DATA_DIR, a MongoDB database per data folder, a controllable clock and a
client that drives the app over HTTP. All data is made up."""
import hashlib
import io
import os
import re
import sqlite3
import sys
import uuid
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from PIL import Image
from pymongo import MongoClient
from pymongo.errors import PyMongoError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from smriticare import clock, create_app, db, google  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
TEST_CLIENT_ID = "test-client-id.apps.googleusercontent.com"
_TEST_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_TEST_PUBLIC_KEY = _TEST_PRIVATE_KEY.public_key()
PDF = b"%PDF-1.4\n% made-up test file\n"


def sign_google_token(nonce, sub="sub-meera", email="meera@example.test", name="Meera",
                      aud=TEST_CLIENT_ID, iss="https://accounts.google.com",
                      email_verified=True, exp_offset=300, key=_TEST_PRIVATE_KEY,
                      algorithm="RS256", extra=None):
    import time
    now = int(time.time())
    payload = {
        "iss": iss,
        "aud": aud,
        "sub": sub,
        "email": email,
        "email_verified": email_verified,
        "name": name,
        "iat": now,
        "exp": now + exp_offset,
    }
    if nonce is not None:
        payload["nonce"] = nonce
    if extra:
        payload.update(extra)
    return jwt.encode(payload, key, algorithm=algorithm)
TEST_MONGO_URL = os.environ.get("TEST_MONGO_URL", "mongodb://127.0.0.1:27117")
_SHARED_CLIENT = None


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


def picture(kind: str, size=(64, 48), colour="white", **options) -> bytes:
    """A real, small image of a blank slip."""
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, kind, **options)
    return out.getvalue()


PNG = picture("PNG")
JPG = picture("JPEG")


class Clock:
    def __init__(self):
        self.set(2027, 1, 4, 10, 0)

    def set(self, *parts):
        self.at = int(datetime(*parts, tzinfo=IST).timestamp())

    def advance(self, days=0, seconds=0):
        self.at += days * 86400 + seconds

    @property
    def today(self):
        return datetime.fromtimestamp(self.at, IST).date()

    def day(self, offset=0):
        return (self.today + timedelta(days=offset)).isoformat()


@pytest.fixture
def now(monkeypatch):
    fake = Clock()
    monkeypatch.setattr(clock, "now", lambda: fake.at)
    return fake


@pytest.fixture
def make_app(tmp_path, now, monkeypatch, mongo_client):
    for name in list(os.environ):
        if name in ("DATA_DIR", "PUBLIC_URL", "OPEN_SIGNUP", "SIGNUP_CODES", "PLANS_JSON", "APP_TZ",
                    "GOOGLE_CLIENT_ID", "ADMIN_EMAILS") \
                or name.startswith(("AI_", "MONGO_", "GEMINI_")):
            monkeypatch.delenv(name)
    monkeypatch.setattr(google, "signing_key", lambda _credential: _TEST_PUBLIC_KEY)

    run = uuid.uuid4().hex[:12]
    used = set()

    def db_name(data_dir):
        digest = hashlib.sha256(os.path.abspath(data_dir).encode("utf-8")).hexdigest()[:12]
        return f"sc_t_{run}_{digest}"[:63]

    def build(**config):
        data_dir = str(config.pop("DATA_DIR", tmp_path / "data"))
        name = config.pop("MONGO_DB", db_name(data_dir))
        used.add(name)
        cfg = {
            "DATA_DIR": data_dir,
            "MONGO_URL": TEST_MONGO_URL,
            "MONGO_DB": name,
            "GOOGLE_CLIENT_ID": TEST_CLIENT_ID,
            "MIN_FREE_MB": 0,
            "TESTING": True,
            **config,
        }
        db.migrate(cfg)
        return create_app(cfg)

    yield build
    for name in used:
        mongo_client.drop_database(name)


# The made-up adapter, on your own computer: for every test that reads a slip.
FAKE = {"AI_PROVIDER": "fake", "PUBLIC_URL": "http://localhost"}


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def ai_app(make_app):
    return make_app(**FAKE)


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
        "token_hash TEXT PRIMARY KEY, user_id INTEGER, family_id INTEGER, csrf_token TEXT, "
        "flash TEXT, created_at INTEGER, last_seen_at INTEGER)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS attempts (key TEXT NOT NULL, at INTEGER NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS ai_months (month TEXT PRIMARY KEY, reads INTEGER NOT NULL)"
    )
    return [sql for _name, sql in triggers]


@contextmanager
def whole(app, write=False):
    """One in-memory sqlite3 connection with the full schema, all families, sessions,
    attempts and ai_months. With write=True, saves changes back to MongoDB."""
    mdb = db.mongo(app.config)
    conn = sqlite3.connect(":memory:", isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        triggers = _build_schema_without_triggers(conn)
        conn.execute("PRAGMA foreign_keys=OFF")

        orig_docs = {doc["_id"]: doc for doc in mdb.families.find({})}
        family_tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' "
                "AND name NOT IN ('sessions', 'attempts', 'ai_months')"
            ).fetchall()
        ]
        auto_tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name != 'families' AND name NOT LIKE 'sqlite_%' "
                "AND sql LIKE '%AUTOINCREMENT%'"
            ).fetchall()
        ]
        max_seq = {}
        for fid in sorted(orig_docs):
            doc = orig_docs[fid]
            tables = doc.get("tables", {})
            for table in family_tables:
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

        # Populate sqlite_sequence so AUTOINCREMENT matches MongoDB docs.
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
                "INSERT INTO sessions(token_hash, user_id, family_id, csrf_token, flash, created_at, last_seen_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (token_hash, s["user_id"], s["family_id"], s["csrf_token"], s.get("flash"),
                 s["created_at"], s["last_seen_at"]),
            )

        orig_attempts = []
        for t in mdb.throttle.find({}):
            for hit in t.get("hits", []):
                orig_attempts.append((t["_id"], hit["at"]))
                conn.execute("INSERT INTO attempts(key, at) VALUES (?, ?)", (t["_id"], hit["at"]))

        orig_months = {d["_id"]: d["reads"] for d in mdb.ai_months.find({})}
        for month, reads in orig_months.items():
            conn.execute("INSERT INTO ai_months(month, reads) VALUES (?, ?)", (month, reads))

        for sql in triggers:
            conn.execute(sql)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA recursive_triggers=ON")

        yield conn

        if write:
            def collect(fid):
                new_tables = {}
                for table in family_tables:
                    if table == "families":
                        rows = conn.execute("SELECT * FROM families WHERE id=?", (fid,)).fetchall()
                    else:
                        rows = conn.execute(
                            f"SELECT * FROM {table} WHERE family_id=? ORDER BY rowid", (fid,)
                        ).fetchall()
                    new_tables[table] = [dict(r) for r in rows]
                return new_tables

            current_fids = {r[0] for r in conn.execute("SELECT id FROM families").fetchall()}
            for fid, doc in orig_docs.items():
                if fid not in current_fids:
                    mdb.families.delete_one({"_id": fid})
                    mdb.sessions.delete_many({"family_id": fid})
                    continue
                new_tables = collect(fid)
                new_seq = dict(doc.get("seq", {}))
                for table in family_tables:
                    if table in new_seq or table in auto_tables:
                        vals = [r["id"] for r in new_tables[table] if "id" in r and r["id"] is not None]
                        if vals:
                            new_seq[table] = max(new_seq.get(table, 0), max(vals))
                if new_tables != doc.get("tables", {}) or new_seq != doc.get("seq", {}):
                    mdb.families.replace_one({"_id": fid}, {
                        "_id": fid,
                        "rev": doc["rev"] + 1,
                        "schema": doc["schema"],
                        "tables": new_tables,
                        "seq": new_seq,
                    })

            for fid in current_fids - set(orig_docs):
                new_tables = collect(fid)
                new_seq = {}
                for table in auto_tables:
                    if table in new_tables:
                        vals = [r["id"] for r in new_tables[table] if "id" in r and r["id"] is not None]
                        new_seq[table] = max(vals, default=fid * 1_000_000)
                mdb.families.insert_one({
                    "_id": fid,
                    "rev": 1,
                    "schema": db.latest_version(),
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

            cur_months = {r[0]: r[1] for r in conn.execute("SELECT month, reads FROM ai_months").fetchall()}
            for month in set(orig_months) - set(cur_months):
                mdb.ai_months.delete_one({"_id": month})
            for month, reads in cur_months.items():
                if orig_months.get(month) != reads:
                    mdb.ai_months.replace_one({"_id": month}, {"_id": month, "reads": reads}, upsert=True)
    finally:
        conn.close()


class Browser:
    """One person's browser."""

    def __init__(self, app):
        self.app = app
        self.http = app.test_client()

    # --- plumbing ---
    def sql(self, query, *params):
        with whole(self.app) as conn:
            return conn.execute(query, params).fetchall()

    def value(self, query, *params):
        rows = self.sql(query, *params)
        return rows[0][0] if rows else None

    def newest(self, table):
        """The newest row of the signed-in family. Ids of different families do not follow each other."""
        from smriticare.auth import digest
        return self.value(f"SELECT MAX(id) FROM {table} WHERE family_id="
                          "(SELECT family_id FROM sessions WHERE token_hash=?)", digest(self.cookie("smriticare_session")))

    def cookie(self, name):
        for cookie in self.http._cookies.values():
            if cookie.key == name:
                return cookie.value
        return None

    def csrf(self):
        from smriticare.auth import digest
        token = self.cookie("smriticare_session")
        if token:
            found = self.value("SELECT csrf_token FROM sessions WHERE token_hash=?", digest(token))
            if found:
                return found
        if not self.cookie("smriticare_anon"):
            self.http.get("/login")
        return self.cookie("smriticare_anon")

    def get(self, path, **kwargs):
        return self.http.get(path, **kwargs)

    def post(self, path, data=None, csrf=True, **kwargs):
        data = dict(data or {})
        if csrf:
            data.setdefault("csrf", self.csrf())
        return self.http.post(path, data=data, **kwargs)

    def ok(self, path, data=None, status=303, **kwargs):
        response = self.post(path, data, **kwargs)
        assert response.status_code == status, (path, response.status_code, text(response)[:3000])
        return response

    def page(self, path, status=200):
        response = self.get(path)
        assert response.status_code == status, (path, response.status_code)
        return text(response)

    def base(self, form_page, action=None):
        """The hidden version an edit form carries, as the browser would send it back."""
        import html
        source = self.get(form_page).get_data(as_text=True)
        for attributes, body in re.findall(r"<form([^>]*)>(.*?)</form>", source, re.S):
            target = re.search(r'action="([^"]*)"', attributes)
            found = re.search(r'name="base" value="([^"]*)"', body)
            if found and (target[1] if target else form_page) == (action or form_page):
                return html.unescape(found[1])
        raise AssertionError(f"no versioned form for {action or form_page} on {form_page}")

    def base_said(self, visit):
        """The hidden version of "What the doctor said"."""
        source = self.get(f"/visits/{visit}/wrap-up").get_data(as_text=True)
        return re.search(r'name="seen" value="([0-9a-f]{64})"', source)[1]

    def edit(self, path, data, form_page=None, status=303):
        """Open an edit form and save it."""
        return self.ok(path, {"base": self.base(form_page or path, path), **data}, status=status)

    def nonce(self, path="/login"):
        response = self.http.get(path)
        found = re.search(r'name="nonce" value="([^"]+)"', text(response))
        if found:
            return found[1]
        return None

    def google_creds(self, path="/login", login="meera", sub=None, email=None, name=None, **token_kw):
        n = self.nonce(path)
        assert n is not None, f"no nonce on {path}"
        token = sign_google_token(
            n,
            sub=sub or f"sub-{login.lower()}",
            email=email or f"{login.lower()}@example.test",
            name=name or login.title(),
            **token_kw,
        )
        return {"nonce": n, "credential": token}

    # --- journeys ---
    def signup(self, login="meera", family="Kulkarni", code="", **extra):
        path = f"/login?code={code}" if code else "/login"
        creds = self.google_creds(path, login=login, email=extra.pop("email", None),
                                  sub=extra.pop("sub", None), name=extra.pop("name", None))
        resp = self.post("/login", {**creds, "code": code})
        assert resp.status_code == 303, (resp.status_code, text(resp)[:2000])
        if resp.headers["Location"].endswith("/login/finish"):
            finish = self.post("/login/finish", {
                "display_name": login.title(),
                "family_name": family,
                "consent": "1",
                "code": code,
                **extra,
            })
            assert finish.status_code == 303, (finish.status_code, text(finish)[:2000])
        return self

    def login(self, login="meera", sub=None, email=None, name=None, next_url=None, **token_kw):
        creds = self.google_creds("/login", login=login, sub=sub, email=email, name=name, **token_kw)
        if next_url:
            creds["next"] = next_url
        return self.post("/login", creds)

    def add_person(self, name="Savitri", **fields):
        self.ok("/people/new", {"name": name, "adult": "1", "consent_basis": "patient_agreed",
                                "form_key": os.urandom(16).hex(), **fields})
        return self.newest("persons")

    def add_medicine(self, person, name="Metformin", **fields):
        self.ok(f"/people/{person}/medicines/new", {"name": name, "form_key": os.urandom(16).hex(), **fields})
        return self.newest("medicines")

    def add_visit(self, person, date, doctor="Dr Sudha Menon", **fields):
        response = self.ok(f"/people/{person}/visits/new", {
            "doctor": "new", "doctor_name": doctor, "visit_date": date,
            "form_key": os.urandom(16).hex(), **fields})
        return int(response.headers["Location"].rsplit("/", 1)[1])

    def seen(self, medicine):
        return str(self.value("SELECT MAX(id) FROM medicine_events WHERE medicine_id=?", medicine))

    def change(self, medicine, date, **fields):
        return self.ok(f"/medicines/{medicine}/change", {"seen": self.seen(medicine), "date": date, **fields})

    def stop(self, medicine, date, reason=""):
        return self.ok(f"/medicines/{medicine}/stop", {"seen": self.seen(medicine), "date": date, "reason": reason})

    def wrap(self, visit, part, data=None, status=303, **kwargs):
        data = {"form_key": os.urandom(16).hex(), **(data or {})}
        return self.ok(f"/visits/{visit}/wrap-up/{part}", data, status=status, **kwargs)

    def upload(self, person, content=PDF, title="Blood test", date=None, status=303, kind="blood", **fields):
        return self.ok(f"/people/{person}/reports/new", {
            "title": title, "report_date": date or "2027-01-01", "kind": kind, "form_key": os.urandom(16).hex(),
            "file": (io.BytesIO(content), "report.pdf"), **fields},
            status=status, content_type="multipart/form-data")

    def opt_in(self):
        self.ok("/family/ai", {"agreed": "1"})

    def upload_slip(self, person, content=JPG, title="Prescription slip", date=None, **fields):
        self.upload(person, content=content, title=title, date=date, kind="prescription", **fields)
        return self.newest("reports")

    def read_slip(self, report):
        return self.ok(f"/reports/{report}/read")

    def add_question(self, person, question="Why are the feet swelling?"):
        self.ok(f"/people/{person}/questions", {"text": question, "form_key": os.urandom(16).hex()})
        return self.newest("questions")

    def add_follow_up(self, person, task="Book eye check", due=None, who="Rohan"):
        self.ok(f"/people/{person}/follow-ups", {"task": task, "due_date": due, "owner_name": who,
                                                 "form_key": os.urandom(16).hex()})
        return self.newest("follow_ups")

    def invite(self):
        response = self.post("/family/invites")
        assert response.status_code == 200
        return re.search(r'/join/([A-Za-z0-9_-]+)', text(response))[1]

    def join(self, token, login="rohan", sub=None, email=None):
        page = self.http.get(f"/join/{token}")
        if page.status_code != 200:
            return page
        found = re.search(r'name="nonce" value="([^"]+)"', text(page))
        if not found:
            return page
        n = found[1]
        cred = sign_google_token(
            n,
            sub=sub or f"sub-{login.lower()}",
            email=email or f"{login.lower()}@example.test",
            name=login.title(),
        )
        resp = self.post(f"/join/{token}", {"nonce": n, "credential": cred})
        if resp.status_code == 303 and resp.headers.get("Location", "").endswith(f"/join/{token}/finish"):
            return self.post(f"/join/{token}/finish", {"display_name": login.title(), "consent": "1"})
        return resp

    def delete_family(self, family_name="Kulkarni", login="meera", status=303):
        creds = self.google_creds("/family/delete", login=login)
        return self.ok("/family/delete", {"family_name": family_name, **creds}, status=status)


def text(response):
    import html
    return html.unescape(response.get_data(as_text=True))


@pytest.fixture
def owner(app):
    return Browser(app).signup()


@pytest.fixture
def anon(app):
    return Browser(app)
