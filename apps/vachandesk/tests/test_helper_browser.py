"""Tests for app.helper.browser and app.helper_rules."""
import pytest

from app import helper_rules as rules
from app.helper import browser
from conftest import Owner


def test_every_route_is_decided_in_rules(app):
    allowed = set(rules.PAGES) | set(rules.ACTIONS)
    assert not (allowed & rules.NOT_ALLOWED), "endpoint listed as both allowed and not allowed"
    for rule in app.url_map.iter_rules():
        endpoint = rule.endpoint
        if endpoint.startswith("helper.") or endpoint.startswith("admin."):
            assert endpoint not in allowed, (
                f"helper/admin endpoint must not be allowed: {endpoint}"
            )
            assert endpoint in rules.NOT_ALLOWED, (
                f"helper/admin endpoint missing from NOT_ALLOWED: {endpoint}"
            )
        else:
            assert endpoint in allowed or endpoint in rules.NOT_ALLOWED, (
                f"undecided endpoint: {endpoint}"
            )


def test_rules_never_allow_sensitive_endpoints():
    forbidden = {
        "public.login", "public.signup", "public.recover", "public.welcome",
        "settings.index", "settings.setup", "settings.password", "settings.recovery_code",
        "settings.download", "settings.delete", "settings.logout",
        "home.unbilled_list",
        "client.page", "client.approve", "client.decline", "client.question",
    }
    allowed = set(rules.PAGES) | set(rules.ACTIONS)
    assert not (allowed & forbidden)
    assert all(mode in ("now", "ask") for mode in rules.ACTIONS.values())
    assert rules.ACTIONS["clients.new"] == "now"
    assert rules.ACTIONS["extras.new"] == "ask"
    assert rules.ACTIONS["extras.billed"] == "ask"
    assert rules.ACTIONS["extras.delete"] == "ask"
    assert rules.ACTIONS["extras.send"] == "ask"
    assert rules.PHOTO is False


def test_open_page_reads_home_and_refuses_disallowed(app):
    owner = Owner(app)
    owner.client(name="Sharma Foods", contact="Neha")
    with app.test_request_context("/", headers={"Cookie": _cookie(owner)}):
        page = browser.open_page("/")
        assert page.status == 200
        assert "Unbilled" in page.text or page.title
        assert any(path == "/extras/new" for _label, path in page.links)

        with pytest.raises(browser.Refused):
            browser.open_page("/settings")
        with pytest.raises(browser.Refused):
            browser.open_page("/unbilled.csv")
        with pytest.raises(browser.Refused):
            browser.open_page("/login")
        with pytest.raises(browser.Refused):
            browser.open_page("https://example.com/")
        with pytest.raises(browser.Refused):
            browser.open_page("//example.com/clients")


def test_nested_helper_request_is_refused(app):
    owner = Owner(app)
    with app.test_request_context(
        "/",
        headers={"Cookie": _cookie(owner)},
        environ_overrides={"app.helper": True},
    ):
        with pytest.raises(browser.Refused):
            browser.open_page("/")


def test_new_client_prepare_and_send(app):
    owner = Owner(app)
    with app.test_request_context("/clients/new", headers={"Cookie": _cookie(owner)}):
        page = browser.open_page("/clients/new")
        assert len(page.forms) == 1
        form = page.forms[0]
        field_names = [f.name for f in form.fields]
        assert "csrf" not in field_names
        assert set(field_names) == {"name", "contact", "phone", "email"}

        prepared = browser.prepare(
            "/clients/new",
            form.number,
            [
                {"name": "name", "value": "Mehta Studio"},
                {"name": "contact", "value": "Ravi"},
                {"name": "phone", "value": "98222 22222"},
            ],
        )
        assert prepared.endpoint == "clients.new"
        assert prepared.mode == "now"
        assert any(old == "" and new == "Mehta Studio" for _label, old, new in prepared.changes)

        result = browser.send(prepared)
        assert result["state"] == "done"
        assert result["path"].startswith("/clients/")
        assert "Mehta Studio" in result["text"]


def test_prepare_refuses_unknown_field_and_bad_option(app):
    owner = Owner(app)
    cid = owner.client(name="Sharma Foods", contact="Neha")
    pid = owner.project(title="Website", price="50000", client_id=cid)
    with app.test_request_context("/extras/new", headers={"Cookie": _cookie(owner)}):
        page = browser.open_page("/extras/new")
        form = page.forms[0]
        field_names = [f.name for f in form.fields]
        assert "csrf" not in field_names
        assert "form_key" not in field_names
        assert any(f.name == "project" and f.type == "select" for f in form.fields)
        assert any(f.name == "no_charge" and f.type == "checkbox" for f in form.fields)

        with pytest.raises(browser.Refused):
            browser.prepare("/extras/new", form.number, {"csrf": "bad"})
        with pytest.raises(browser.Refused):
            browser.prepare("/extras/new", form.number, {"no_such_field": "x"})
        with pytest.raises(browser.Refused):
            browser.prepare("/extras/new", form.number, {"project": "999999"})
        with pytest.raises(browser.Refused):
            browser.prepare("/extras/new", form.number, {}, button="no such button")

        prepared = browser.prepare(
            "/extras/new",
            form.number,
            {"project": str(pid), "title": "Blog page", "price": "5000"},
            button="draft",
        )
        assert prepared.endpoint == "extras.new"
        assert prepared.mode == "ask"
        result = browser.send(prepared)
        assert result["state"] == "done"
        assert result["path"].startswith("/items/")


def test_send_returns_errors_on_400(app):
    owner = Owner(app)
    with app.test_request_context("/clients/new", headers={"Cookie": _cookie(owner)}):
        prepared = browser.prepare(
            "/clients/new",
            1,
            {"name": "", "contact": ""},
        )
        result = browser.send(prepared)
        assert result["state"] == "errors"
        assert result["errors"]


def test_send_returns_gone_on_exception(app, monkeypatch):
    owner = Owner(app)
    with app.test_request_context("/clients/new", headers={"Cookie": _cookie(owner)}):
        prepared = browser.prepare(
            "/clients/new",
            1,
            {"name": "Crash Test", "contact": "Asha"},
        )

        def boom(*_args, **_kwargs):
            raise RuntimeError("db down")

        monkeypatch.setattr(browser, "_wsgi_call", boom)
        result = browser.send(prepared)
        assert result["state"] == "gone"


def test_text_is_truncated_to_6000(app):
    owner = Owner(app)
    cid = owner.client(name="Long Co", contact="Sam")
    long_text = "x" * 2900
    pid = owner.project(
        title="Big job",
        price="10000",
        client_id=cid,
        included=long_text,
        not_included=long_text,
    )
    owner.extra(pid, title="Detail", price="500", details=long_text, do="draft")
    with app.test_request_context(f"/projects/{pid}", headers={"Cookie": _cookie(owner)}):
        page = browser.open_page(f"/projects/{pid}")
        assert len(page.text) <= 6000


def test_prepare_fields_includes_defaults_with_option_words(app):
    owner = Owner(app)
    cid = owner.client(name="Sharma Foods", contact="Neha")
    owner.project(title="Website", price="50000", client_id=cid)
    with app.test_request_context("/extras/new", headers={"Cookie": _cookie(owner)}):
        prepared = browser.prepare(
            "/extras/new",
            1,
            {"title": "Blog page", "price": "5000"},
            button="draft",
        )
        # Default select field 'project' was omitted by caller, so changed=False,
        # yet it MUST appear in prepared.fields using option words (not raw id).
        project_rows = [r for r in prepared.fields if "project" in r[0].lower()]
        assert project_rows, prepared.fields
        _label, old_disp, new_disp, changed = project_rows[0]
        assert changed is False
        assert old_disp == new_disp
        assert "Website" in new_disp
        assert not new_disp.isdigit()
        # Changed field 'title' is marked changed=True.
        title_rows = [r for r in prepared.fields if r[2] == "Blog page"]
        assert title_rows and title_rows[0][3] is True


def test_send_photo_on_card_with_tiny_flask_app(monkeypatch):
    from flask import Flask, request as flask_request

    mini = Flask(__name__)
    received = {}

    @mini.route("/upload", methods=["GET", "POST"])
    def upload():
        if flask_request.method == "POST":
            f = flask_request.files.get("picture")
            received["filename"] = f.filename if f else None
            received["mimetype"] = f.mimetype if f else None
            received["data"] = f.read() if f else b""
            return "<html><body><main><h1>Uploaded</h1><p>ok</p></main></body></html>"
        return (
            "<html><body><main><h1>Upload photo</h1>"
            "<form method='post' action='/upload' enctype='multipart/form-data'>"
            "<label for='pic'>Photo</label><input id='pic' type='file' name='picture'>"
            "<label for='note'>Note</label><input id='note' type='text' name='note' value='hi'>"
            "<button type='submit'>Send</button>"
            "</form></main></body></html>"
        )

    monkeypatch.setattr(rules, "PAGES", {"upload"})
    monkeypatch.setattr(rules, "ACTIONS", {"upload": "ask"})
    monkeypatch.setattr(rules, "PHOTO", True)

    png = b"\x89PNG\r\n\x1a\n" + b"\x01\x02\x03\x04"
    with mini.test_request_context("/upload"):
        prepared = browser.prepare("/upload", 1, {"note": "check"}, photo=True)
        assert prepared.photo_field == "picture"
        outcome = browser.send(prepared, photo=(png, "image/png"))
        assert outcome["state"] == "done"
        assert received["data"] == png
        assert received["mimetype"] == "image/png"


def test_prepare_photo_refused_when_form_has_no_file_input(app, monkeypatch):
    owner = Owner(app)
    monkeypatch.setattr(rules, "PHOTO", True)
    with app.test_request_context("/clients/new", headers={"Cookie": _cookie(owner)}):
        with pytest.raises(browser.Refused):
            browser.prepare("/clients/new", 1, {"name": "No File"}, photo=True)


def _cookie(owner):
    cookie = owner.web.get_cookie("ws_session")
    return f"{cookie.key}={cookie.value}" if cookie else ""
