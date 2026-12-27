"""A temporary DATA_DIR, a controllable clock and a client that drives the app over HTTP.
All data is made up."""
import io
import os
import re
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from smriticare import clock, create_app, db  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
PASSWORD = "a long test password"
PDF = b"%PDF-1.4\n% made-up test file\n"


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
def make_app(tmp_path, now, monkeypatch):
    for name in list(os.environ):
        if name in ("DATA_DIR", "PUBLIC_URL", "OPEN_SIGNUP", "SIGNUP_CODES", "PLANS_JSON", "APP_TZ") \
                or name.startswith("AI_"):
            monkeypatch.delenv(name)

    def build(**config):
        data_dir = str(config.pop("DATA_DIR", tmp_path / "data"))
        db.migrate(data_dir)
        app = create_app({"DATA_DIR": data_dir, "PASSWORD_METHOD": "pbkdf2:sha256:1", "MIN_FREE_MB": 0,
                          "TESTING": True, **config})
        return app

    return build


# The made-up adapter, on your own computer: for every test that reads a slip.
FAKE = {"AI_PROVIDER": "fake", "PUBLIC_URL": "http://localhost"}


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def ai_app(make_app):
    return make_app(**FAKE)


class Browser:
    """One person's browser."""

    def __init__(self, app):
        self.app = app
        self.http = app.test_client()

    # --- plumbing ---
    def sql(self, query, *params):
        conn = db.connect(self.app.config["DATA_DIR"])
        try:
            return conn.execute(query, params).fetchall()
        finally:
            conn.close()

    def value(self, query, *params):
        rows = self.sql(query, *params)
        return rows[0][0] if rows else None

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

    # --- journeys ---
    def signup(self, login="meera", family="Kulkarni", code="", **extra):
        response = self.post("/signup", {
            "display_name": login.title(), "family_name": family, "login_name": login, "password": PASSWORD,
            "consent": "1", "code": code, **extra})
        assert response.status_code == 200, text(response)
        self.recovery_code = re.search(r'id="code">([^<]+)<', text(response))[1].strip()
        return self

    def login(self, login, password=PASSWORD):
        return self.post("/login", {"login_name": login, "password": password})

    def add_person(self, name="Savitri", **fields):
        self.ok("/people/new", {"name": name, "adult": "1", "consent_basis": "patient_agreed",
                                "form_key": os.urandom(16).hex(), **fields})
        return self.value("SELECT MAX(id) FROM persons")

    def add_medicine(self, person, name="Metformin", **fields):
        self.ok(f"/people/{person}/medicines/new", {"name": name, "form_key": os.urandom(16).hex(), **fields})
        return self.value("SELECT MAX(id) FROM medicines")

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
        return self.value("SELECT MAX(id) FROM reports")

    def read_slip(self, report):
        return self.ok(f"/reports/{report}/read")

    def add_question(self, person, question="Why are the feet swelling?"):
        self.ok(f"/people/{person}/questions", {"text": question, "form_key": os.urandom(16).hex()})
        return self.value("SELECT MAX(id) FROM questions")

    def add_follow_up(self, person, task="Book eye check", due=None, who="Rohan"):
        self.ok(f"/people/{person}/follow-ups", {"task": task, "due_date": due, "owner_name": who,
                                                 "form_key": os.urandom(16).hex()})
        return self.value("SELECT MAX(id) FROM follow_ups")

    def invite(self):
        response = self.post("/family/invites")
        assert response.status_code == 200
        return re.search(r'/join/([A-Za-z0-9_-]+)', text(response))[1]

    def join(self, token, login="rohan"):
        return self.post(f"/join/{token}", {"display_name": login.title(), "login_name": login,
                                            "password": PASSWORD, "consent": "1"})


def text(response):
    import html
    return html.unescape(response.get_data(as_text=True))


@pytest.fixture
def owner(app):
    return Browser(app).signup()


@pytest.fixture
def anon(app):
    return Browser(app)
