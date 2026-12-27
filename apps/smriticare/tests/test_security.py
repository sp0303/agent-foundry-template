"""CSRF, throttling, headers, the URL prefix, session ends, logs and settings."""
import logging
import sqlite3

import pytest

from conftest import FAKE, PASSWORD, Browser, text
from smriticare import create_app


def post_routes(app):
    return [rule for rule in app.url_map.iter_rules() if "POST" in rule.methods]


def fill(rule, values=None):
    path = rule.rule
    for name in rule.arguments:
        value = (values or {}).get(name, "1")
        path = path.replace(f"<int:{name}>", str(value)).replace(f"<{name}>", str(value))
    assert "<" not in path, rule.rule
    return path


@pytest.mark.parametrize("token", [None, "wrong"])
def test_every_post_route_needs_the_csrf_token(make_app, token):
    app = make_app(**FAKE)
    owner = Browser(app).signup()
    owner.opt_in()
    routes = post_routes(app)
    assert len(routes) > 40
    data = {} if token is None else {"csrf": token}
    for rule in routes:
        browser = Browser(app) if rule.endpoint.startswith("auth.") and rule.rule in (
            "/signup", "/login", "/recover", "/join/<token>") else owner
        response = browser.http.post(fill(rule), data=data)
        assert response.status_code == 400, rule.rule
        assert "out of date" in text(response), rule.rule


def test_logged_out_login_throttle_and_expiry(owner, app, now):
    browser = Browser(app)
    for _ in range(8):
        assert browser.login("meera", "wrong password!").status_code == 400
    assert browser.login("meera").status_code == 429
    now.advance(seconds=901)
    assert browser.login("meera").status_code == 303


def test_successful_logins_are_not_counted(owner, app):
    for _ in range(12):
        assert Browser(app).login("meera").status_code == 303


def test_per_address_and_per_name_limits(owner, app, now):
    browser = Browser(app)
    for number in range(60):
        assert browser.login(f"user{number}", "wrong password!").status_code == 400
    assert browser.login("meera").status_code == 429
    now.advance(seconds=3601)
    for number in range(50):
        response = browser.post("/login", {"login_name": "meera", "password": "wrong password!"},
                                environ_base={"REMOTE_ADDR": f"10.0.{number}.1"})
        assert response.status_code == 400
    blocked = browser.post("/login", {"login_name": "meera", "password": PASSWORD},
                           environ_base={"REMOTE_ADDR": "10.9.9.9"})
    assert blocked.status_code == 429
    now.advance(seconds=3601)
    assert browser.login("meera").status_code == 303


def test_sign_up_throttle(app, now):
    browser = Browser(app)
    for _ in range(10):
        assert browser.post("/signup", {}).status_code == 400
    assert browser.post("/signup", {}).status_code == 429
    now.advance(seconds=3601)
    assert browser.post("/signup", {}).status_code == 400


def test_password_confirmations_are_throttled(owner):
    for _ in range(8):
        owner.ok("/family/delete", {"family_name": "Kulkarni", "password": "wrong"}, status=400)
    owner.ok("/family/delete", {"family_name": "Kulkarni", "password": PASSWORD}, status=429)
    assert owner.value("SELECT COUNT(*) FROM families") == 1


def test_sessions_end_after_30_idle_days_and_90_in_total(owner, app, now):
    now.advance(days=30, seconds=-1)
    assert owner.get("/people").status_code == 200
    now.advance(days=30)
    assert owner.get("/people").status_code == 303

    fresh = Browser(app)
    fresh.login("meera")
    for _ in range(4):
        now.advance(days=22)
        assert fresh.get("/people").status_code == 200
    now.advance(days=2)
    assert fresh.get("/people").status_code == 303


def test_page_headers(owner, anon):
    for response in (owner.get("/"), anon.get("/welcome"), owner.get("/nothing-here")):
        headers = response.headers
        assert headers["Cache-Control"] == "private, no-store"
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["Referrer-Policy"] == "same-origin"
        assert "camera=()" in headers["Permissions-Policy"]
        assert "Strict-Transport-Security" not in headers
    csp = owner.get("/").headers["Content-Security-Policy"]
    assert "default-src 'none'; script-src 'self'; style-src 'self';" in csp and "frame-ancestors 'none'" in csp
    assert "unsafe" not in csp
    assert "private" not in anon.get("/static/app.css").headers.get("Cache-Control", "")


def test_https_sets_secure_cookie_and_hsts(make_app):
    app = make_app(PUBLIC_URL="https://example.in")
    browser = Browser(app)
    response = browser.http.get("https://example.in/signup")
    assert response.headers["Strict-Transport-Security"] == "max-age=31536000"
    cookie = response.headers["Set-Cookie"]
    for part in ("smriticare_anon=", "Secure", "HttpOnly", "SameSite=Lax", "Path=/"):
        assert part in cookie


@pytest.mark.parametrize("strips", [True, False])
def test_url_prefix_with_and_without_stripping(make_app, now, strips):
    app = make_app(PUBLIC_URL="http://localhost/smriticare")
    base = "" if strips else "/smriticare"
    browser = Browser(app)

    assert browser.get(f"{base}/").headers["Location"] == "/smriticare/welcome"
    assert browser.get(f"{base}/people").headers["Location"] == "/smriticare/login?next=/people"
    page = browser.page(f"{base}/welcome")
    assert 'href="/smriticare/static/app.css"' in page and 'href="/smriticare/signup"' in page
    browser.http.get(f"{base}/login")
    anon = next(c for c in browser.http._cookies.values() if c.key == "smriticare_anon")
    assert anon.path == "/smriticare"

    token = browser.cookie("smriticare_anon") or anon.value
    # A proxy that strips the prefix still receives the cookie the browser holds for it.
    response = app.test_client(use_cookies=False).post(f"{base}/signup", data={
        "csrf": token, "display_name": "Meera", "family_name": "K", "login_name": "meera",
        "password": PASSWORD, "consent": "1"}, headers={"Cookie": f"smriticare_anon={token}"})
    assert response.status_code == 200 and 'action="/smriticare/start"' in text(response)
    assert "Path=/smriticare" in response.headers["Set-Cookie"]


def test_prefixed_pages_have_no_unprefixed_links(make_app, now):
    import re
    app = make_app(PUBLIC_URL="http://localhost/smriticare")
    browser = Browser(app)
    browser.http.get("/smriticare/signup")
    anon = next(c for c in browser.http._cookies.values() if c.key == "smriticare_anon")
    browser.http.post("/smriticare/signup", data={
        "csrf": anon.value, "display_name": "Meera", "family_name": "K", "login_name": "meera",
        "password": PASSWORD, "consent": "1"})
    for path in ("/", "/people", "/family", "/people/new", "/account", "/start/person", "/follow-ups", "/sample"):
        response = browser.http.get(f"/smriticare{path}")
        assert response.status_code == 200, path
        for target in re.findall(r'(?:href|action|src)="(/[^"]*)"', text(response)):
            assert target.startswith("/smriticare"), (path, target)


def test_invite_link_uses_public_url(make_app, now):
    app = make_app(PUBLIC_URL="http://localhost/smriticare")
    browser = Browser(app)
    browser.http.get("/smriticare/signup")
    anon = next(c for c in browser.http._cookies.values() if c.key == "smriticare_anon")
    browser.http.post("/smriticare/signup", data={
        "csrf": anon.value, "display_name": "Meera", "family_name": "K", "login_name": "meera",
        "password": PASSWORD, "consent": "1"})
    token = browser.value("SELECT csrf_token FROM sessions")
    page = text(browser.http.post("/smriticare/family/invites", data={"csrf": token}))
    assert "http://localhost/smriticare/join/" in page


def test_proxy_hops_gives_the_client_address(make_app, caplog):
    app = make_app(PROXY_HOPS="1")
    with caplog.at_level(logging.INFO, "smriticare"):
        app.test_client().get("/welcome", headers={"X-Forwarded-For": "203.0.113.9"})
    assert "203.0.113.9" in caplog.text


def test_logs_hold_no_values_or_tokens_even_after_an_error(owner, app, caplog, monkeypatch):
    token = owner.invite()
    person = owner.add_person("Zzpersonname")

    def explode(*args, **kwargs):
        raise sqlite3.OperationalError("boom Zzsecretvalue")

    with caplog.at_level(logging.INFO):
        Browser(app).get(f"/join/{token}?q=Zzquery")
        owner.add_medicine(person, "Zzmedicine")
        monkeypatch.setattr("smriticare.questions.add", explode)
        response = owner.post(f"/people/{person}/questions", {"text": "Zzsecretvalue"})
    assert response.status_code == 500
    assert "Something went wrong on our side" in text(response) and "Zz" not in text(response)
    assert "OperationalError" in caplog.text and "/join/<token>" in caplog.text
    for secret in (token, "Zzpersonname", "Zzmedicine", "Zzsecretvalue", "Zzquery", owner.csrf()):
        assert secret not in caplog.text


def test_too_large_request_gets_a_readable_page(owner):
    person = owner.add_person()
    response = owner.post(f"/people/{person}/reports/new", {"title": "x" * (26 * 1024 * 1024)})
    assert response.status_code == 413 and "too big" in text(response)


def test_health_check(app, anon):
    assert anon.get("/healthz").get_json() == {"status": "ok"}


def test_health_check_fails_without_the_database(app, anon, monkeypatch):
    from pymongo.errors import PyMongoError
    from smriticare import db

    def down(*args, **kwargs):
        raise PyMongoError("database down")

    monkeypatch.setattr(db, "mongo", down)
    assert anon.get("/healthz").status_code == 503


def test_app_refuses_to_start_without_init(tmp_path, mongo_client):
    import uuid
    from conftest import TEST_MONGO_URL
    name = f"sc_t_noinit_{uuid.uuid4().hex[:12]}"
    try:
        with pytest.raises(SystemExit, match="init"):
            create_app({"DATA_DIR": str(tmp_path / "empty"), "MONGO_URL": TEST_MONGO_URL, "MONGO_DB": name})
    finally:
        mongo_client.drop_database(name)


@pytest.mark.parametrize("name, value", [
    ("PUBLIC_URL", "example.in"), ("PROXY_HOPS", "one"), ("APP_TZ", "Moon/Base"), ("OPEN_SIGNUP", "yes"),
    ("SIGNUP_CODES", "abc"), ("SIGNUP_CODES", "CODE-1:none"), ("PLANS_JSON", "{}"),
    ("PLANS_JSON", '{"free":{"people":"5","storage_mb":1}}'), ("BACKUP_DAYS", "0"), ("MIN_FREE_MB", "-1")])
def test_bad_settings_stop_start_up(tmp_path, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(SystemExit, match=name):
        create_app({"DATA_DIR": str(tmp_path)})


def test_typed_markup_is_shown_as_text(owner, now):
    nasty = '<script>alert(1)</script> "q" {braces} =1+1 नमस्ते 😀'
    person = owner.add_person(nasty, allergies=nasty)
    owner.add_medicine(person, nasty)
    owner.add_question(person, nasty)
    visit = owner.add_visit(person, now.day(1), doctor=nasty)
    for path in ("/", f"/people/{person}", f"/visits/{visit}", f"/visits/{visit}/brief",
                 f"/visits/{visit}/wrap-up", "/doctors", f"/people/{person}/medicines", f"/people/{person}/delete"):
        response = owner.get(path)
        assert response.status_code == 200, path
        assert "<script>alert" not in response.get_data(as_text=True), path
    assert "{braces}" in owner.page(f"/visits/{visit}/brief")


def test_maker_footer_on_every_page_once(owner, anon):
    line = "A Sharat Patnayakuni product"
    for response in (anon.get("/welcome"), owner.get("/"), owner.get("/nothing-here")):
        assert text(response).count(line) == 1
