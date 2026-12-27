import re
import secrets
import sys
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import clock, create_app, db  # noqa: E402
from app.cli import initialise  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
FAST_HASH = "pbkdf2:sha256:1"


def ist(year, month, day, hour=0, minute=0, second=0):
    return int(datetime(year, month, day, hour, minute, second, tzinfo=IST).timestamp())


class Clock:
    def __init__(self):
        self.at = ist(2026, 6, 20, 10, 0)

    def __call__(self):
        return self.at

    def set(self, *parts):
        self.at = ist(*parts)

    def forward(self, seconds=0, days=0):
        self.at += seconds + days * 86400


@pytest.fixture(autouse=True)
def fake_clock(monkeypatch):
    fake = Clock()
    monkeypatch.setattr(clock, "now", fake)
    return fake


@pytest.fixture
def make_app(tmp_path):
    def make(folder="data", **config):
        app = create_app({"DATA_DIR": str(tmp_path / folder), "PASSWORD_HASH_METHOD": FAST_HASH,
                          "OPERATOR_NAME": "Op", "OPERATOR_CONTACT": "op@example.com", **config})
        app.testing = True
        initialise(app.config)
        return app
    return make


@pytest.fixture
def app(make_app):
    return make_app()


def csrf_in(html):
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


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
    """A signed-in business driving the app over HTTP."""

    def __init__(self, app, login="kite", business="Kite Studio", password="correct horse"):
        self.app = app
        self.login = login
        self.password = password
        self.business = business
        self.web = app.test_client()
        response = self.web.post("/signup", data={
            "csrf": self.anon_csrf("/signup"), "login_name": login, "password": password})
        assert response.status_code == 200, text_of(response)
        self.recovery = re.search(r'id="recovery-code">([^<]+)<', response.get_data(as_text=True)).group(1)
        self.ok(self.post("/setup", {"business_name": business, "phone": "98000 00000",
                                     "gst_mode": "excluding"}))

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
        conn = db.connect(db.path(self.app.config["DATA_DIR"]))
        try:
            row = conn.execute(sql, params).fetchone()
            return None if row is None else (row[0] if len(row) == 1 else dict(row))
        finally:
            conn.close()

    @property
    def id(self):
        return self.one("SELECT id FROM workspaces WHERE login_name=?", self.login)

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
        return int(response.location.rsplit("/", 1)[1])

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


def turn_on(owner):
    """Opt in to drafting, agreeing to the notice as it is shown."""
    version = re.search(r'name="version" value="([0-9a-f]+)"',
                        owner.get("/settings/ai").get_data(as_text=True))[1]
    owner.ok(owner.post("/settings/ai", {"version": version}))


def paste(owner, project, text, form_key=None):
    return owner.post(f"/projects/{project}/paste",
                      {"message": text, "form_key": form_key or secrets.token_hex(8)})


def visit(owner, item_id):
    return Visitor(owner.app, owner.link(item_id))


def approve_extra(owner, project_id, name="Neha Sharma", **kw):
    item = owner.extra(project_id, **kw)
    assert visit(owner, item).approve(name).status_code == 303
    return item


def dump(app, workspace_id):
    """Every row of one workspace, to prove nothing changed."""
    conn = db.connect(db.path(app.config["DATA_DIR"]))
    try:
        tables = ["clients", "projects", "items", "approvals", "questions", "billings",
                  "set_asides"]
        data = {t: [tuple(r) for r in conn.execute(
            f"SELECT * FROM {t} WHERE workspace_id=? ORDER BY 1", (workspace_id,))] for t in tables}
        data["workspaces"] = [tuple(r) for r in conn.execute(
            "SELECT * FROM workspaces WHERE id=?", (workspace_id,))]
        return data
    finally:
        conn.close()


def race(app, *calls):
    """Run calls in threads that all reach the write lock before any of them may take it."""
    blocker = db.connect(db.path(app.config["DATA_DIR"]))
    blocker.execute("BEGIN IMMEDIATE")
    results = [None] * len(calls)

    def run(index, call):
        results[index] = call()

    threads = [threading.Thread(target=run, args=(i, c)) for i, c in enumerate(calls)]
    try:
        for thread in threads:
            thread.start()
        threads[0].join(0.15)
        assert all(t.is_alive() for t in threads), "a call did not wait for the lock"
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()
    for thread in threads:
        thread.join(10)
    return results
