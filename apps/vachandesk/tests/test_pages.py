"""K11 and the rules every page and request follows."""
import io
import json
import logging
import re
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from flask import url_for

from app import messages
from app.auth import ANON_COOKIE
from app.projects import timeline
from conftest import Owner, approve_extra, csrf_in, make_id_token, nonce_in, text_of, visit

APP = Path(__file__).resolve().parents[1] / "app"

PUBLIC = {"/healthz", "/static/<path:filename>", "/welcome", "/privacy", "/signup", "/login",
          "/goodbye", "/c/<token>", "/c/<token>/approve", "/c/<token>/decline",
          "/c/<token>/question"}


def all_paths(app):
    for rule in app.url_map.iter_rules():
        values = {name: ("x" if name in ("filename", "token") else 1) for name in rule.arguments}
        with app.test_request_context():
            yield rule, url_for(rule.endpoint, **values)


def test_login_redirect_for_every_private_route(app):
    web = app.test_client()
    private = 0
    for rule, path in all_paths(app):
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            response = web.open(path, method=method)
            sent_to_login = response.status_code == 303 and "/login" in response.location
            if rule.rule == "/signup":
                assert response.status_code == 303 and response.location == "/login", (
                    rule.rule, response.status_code, response.location)
            elif rule.rule in PUBLIC:
                assert not sent_to_login, rule.rule
            elif path == "/" and method == "GET":
                assert response.location == "/welcome"
            else:
                assert sent_to_login, (method, rule.rule, response.status_code)
                private += 1
    assert private >= 30
    assert web.get("/no/such/page").location.startswith("/login?next=")
    assert web.post("/clients").status_code == 303


def test_csrf_on_every_post_route(app, owner):
    token = owner.csrf()
    anon = app.test_client()
    anon.get("/login")
    tried = 0
    for rule, path in all_paths(app):
        if "POST" not in rule.methods or rule.rule.startswith("/c/"):
            continue
        web = anon if rule.rule in PUBLIC else owner.web
        for data in ({}, {"csrf": "wrong"}, {"csrf": ""}):
            assert web.post(path, data=data).status_code == 400, (rule.rule, data)
        tried += 1
    assert tried >= 25 and token
    stranger = app.test_client()  # no anon cookie at all
    assert stranger.post("/login", data={"csrf": "x"}).status_code == 400


def pages_of(owner):
    project = owner.project(delivery_date="2026-07-10", included="Pages")
    done = approve_extra(owner, project)
    waiting = owner.extra(project, title="Waiting one")
    visit(owner, waiting).ask("A question?")
    draft = owner.extra(project, title="Draft one", do="draft")
    note = owner.noted(project)
    client = owner.one("SELECT id FROM clients")
    signed_in = ["/", "/clients", "/clients/new", f"/clients/{client}", f"/clients/{client}/edit",
                 f"/clients/{client}/projects/new", f"/projects/{project}", f"/projects/{project}/edit",
                 f"/projects/{project}/statement", "/extras/new", "/extras/noted/new",
                 f"/items/{done}", f"/items/{waiting}", f"/items/{draft}", f"/items/{note}",
                 f"/items/{draft}/edit", f"/items/{waiting}/share", "/settings",
                 "/settings/delete", "/privacy"]
    public = ["/welcome", "/login", "/goodbye", "/privacy",
              owner.link(waiting), owner.link(done), "/c/" + "a" * 26]
    return signed_in, public


def test_no_inline_script_or_style_anywhere(app, owner):
    signed_in, public = pages_of(owner)
    for web, paths in ((owner.web, signed_in), (app.test_client(), public)):
        for path in paths:
            html = web.get(path).get_data(as_text=True)
            assert "<style" not in html and not re.search(r"\sstyle\s*=", html), path
            assert not re.search(r"<[^>]*\son[a-z]+\s*=", html), path
            assert not re.search(r"<script(?![^>]*\ssrc=)", html), path
            assert not re.search(r'(src|href)="https?://(?!wa\.me|localhost:8000|accounts\.google\.com/gsi/client)', html), path


def test_security_headers(owner, make_app):
    response = owner.get("/")
    csp = response.headers["Content-Security-Policy"]
    assert "default-src 'none'" in csp and "script-src 'self'" in csp and "unsafe" not in csp
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "same-origin"
    assert response.headers["Cache-Control"] == "private, no-store"
    assert "Strict-Transport-Security" not in response.headers
    assert "private" not in owner.get("/static/app.css").headers.get("Cache-Control", "")
    secure = make_app("s", PUBLIC_URL="https://v.example")
    web = secure.test_client()
    response = web.get("/login", base_url="https://v.example")
    assert response.headers["Strict-Transport-Security"] == "max-age=31536000"
    cookie = response.headers["Set-Cookie"]
    assert cookie.startswith(ANON_COOKIE) and all(f in cookie for f in ("Secure", "HttpOnly", "SameSite=Lax"))


def test_k11_fast_path_fields(owner):
    owner.project()
    html = owner.get("/extras/new").get_data(as_text=True)
    form = re.search(r'<form method="post" class="extra-form".*?</form>', html, re.S).group(0)
    visible = re.sub(r"<fieldset.*?</fieldset>|<details.*?</details>|<input type=\"hidden\"[^>]*>",
                     "", form, flags=re.S)
    assert re.findall(r'<(?:input|select|textarea)[^>]*\sname="([^"]+)"', visible) == \
        ["project", "title", "price"]
    # The collapsed blocks hold nothing required.
    hidden = "".join(re.findall(r"<fieldset.*?</fieldset>|<details.*?</details>", form, re.S))
    assert "required" not in hidden


def test_fast_path_new_client_and_project_in_one_go(owner):
    response = owner.post("/extras/new", {
        "project": "new", "client_name": "Sharma", "contact": "Neha", "phone": "+91 98111 11111",
        "project_title": "Site", "agreed_price": "1,00,000", "title": "Extra", "price": "₹4,000.50"})
    assert response.status_code == 303 and response.location.endswith("/share")
    assert owner.one("SELECT phone FROM clients") == "919811111111"
    assert owner.one("SELECT price_paise FROM items") == 400050
    missing = owner.post("/extras/new", {"project": "new", "title": "t", "price": "1"})
    assert missing.status_code == 400 and owner.one("SELECT COUNT(*) FROM clients") == 1


def test_draft_without_price(owner):
    project = owner.project()
    item = owner.extra(project, price="", do="draft")
    assert "No price yet" in owner.text(f"/items/{item}")
    response = owner.post(f"/items/{item}/send")
    assert response.status_code == 400 and "Enter a price" in text_of(response)
    assert owner.status(item) == "draft"
    send = owner.post("/extras/new", {"project": str(project), "title": "t", "price": "", "do": "send"})
    assert send.status_code == 400
    assert owner.post(f"/items/{item}/edit", {"title": "t", "price": "", "do": "send"}).status_code == 400
    owner.ok(owner.post(f"/items/{item}/edit", {"title": "t", "price": "5", "do": "send"}))


def test_form_key_stops_double_submits(owner):
    project = owner.project()
    form = {"project": str(project), "title": "t", "price": "1", "form_key": "abc"}
    first = owner.post("/extras/new", form)
    second = owner.post("/extras/new", form)
    assert second.location == first.location.replace("/share", "")
    note = {"project": str(project), "title": "n", "price": "1", "agreed_on": "2026-06-20",
            "form_key": "def"}
    owner.post("/extras/noted/new", note)
    owner.post("/extras/noted/new", note)
    assert owner.one("SELECT COUNT(*) FROM items") == 2


def test_plan_limits(make_app):
    app = make_app(PLANS_JSON='{"free":{"projects":1,"extras":2}}')
    owner = Owner(app)
    project = owner.project()
    assert owner.post(f"/clients/{owner.one('SELECT id FROM clients')}/projects/new", {"title": "t", "agreed_price": "1"}).status_code == 409
    assert owner.post("/extras/new", {"project": "new", "client_name": "c", "contact": "c",
                                      "project_title": "p", "agreed_price": "1", "title": "t",
                                      "price": "1"}).status_code == 409
    assert owner.one("SELECT COUNT(*) FROM clients") == 1  # the client was rolled back too
    first = owner.extra(project)
    owner.noted(project)
    response = owner.post("/extras/new", {"project": str(project), "title": "t", "price": "1"})
    assert response.status_code == 409 and "limit for extras" in text_of(response)
    assert owner.post(f"/items/{first}/revise").status_code == 409  # versions count too
    assert "2 of 2 extras used" in owner.text("/settings")


def test_gst_change_reaches_only_untouched_projects(owner):
    touched = owner.project(title="A")
    fresh = owner.project(title="B", client_id=owner.one("SELECT id FROM clients"))
    owner.extra(touched)
    draft = owner.extra(fresh, do="draft")
    owner.ok(owner.post("/settings", {"business_name": "Kite Studio", "phone": "9800000000",
                                      "gst_mode": "including"}))
    assert owner.one("SELECT gst_mode FROM projects WHERE id=?", touched) == "excluding"
    assert owner.one("SELECT gst_mode FROM projects WHERE id=?", fresh) == "including"
    assert owner.one("SELECT gst_mode FROM items WHERE id=?", draft) == "including"
    assert "Prices including GST." in owner.text(f"/projects/{fresh}/statement")


def test_project_lock_after_a_yes(owner):
    project = owner.project()
    assert "Agreed price (₹)" in owner.text(f"/projects/{project}/edit")
    approve_extra(owner, project)
    page = owner.text(f"/projects/{project}/edit")
    assert "Locked now that your client has said yes" in page and "Agreed price (₹)" not in page
    for field in ("agreed_price", "included", "not_included", "delivery_date"):
        assert owner.post(f"/projects/{project}/edit", {"title": "t", field: "1"}).status_code == 409
    owner.ok(owner.post(f"/projects/{project}/edit", {"title": "Renamed"}))


def test_link_is_the_same_each_time(owner):
    item = owner.extra(owner.project())
    assert owner.link(item) == owner.link(item)


HARD = "A & B # 100% +1 = ?\nनमस्ते 🎉 \"quoted\" <tag>"


def test_message_links_round_trip():
    url = messages.whatsapp("919800000000", HARD)
    assert url.startswith("https://wa.me/919800000000?text=")
    assert parse_qs(urlsplit(url).query, strict_parsing=True)["text"] == [HARD]
    assert messages.whatsapp(None, "x") == "https://wa.me/?text=x"
    mail = messages.mailto("a+b@example.com", HARD, HARD)
    parts = dict(p.split("=", 1) for p in urlsplit(mail).query.split("&"))
    assert unquote(mail[len("mailto:"):].split("?")[0]) == "a+b@example.com"
    assert unquote(parts["subject"]) == HARD
    assert unquote(parts["body"]) == HARD.replace("\n", "\r\n")
    assert "%0D%0A" in parts["body"] and "+" not in parts["body"]


def test_messages_by_kind(owner, fake_clock):
    client = owner.client(email="n@example.com")
    project = owner.project(title="R&D #1 100%", client_id=client)
    item = owner.extra(project, title="Page + form & नमस्ते", valid_until="2026-06-22")
    html = owner.get(f"/items/{item}/share").get_data(as_text=True)
    wa = re.search(r'href="(https://wa\.me/919811111111\?text=[^"]+)"', html).group(1)
    text = parse_qs(urlsplit(wa).query)["text"][0]
    assert text.startswith("Hi Neha, adding this up") and "₹4,000 excluding GST" in text
    assert "Page + form & नमस्ते" in text and owner.link(item) in text and "Kite Studio" in text
    assert "mailto:n@example.com?subject=" in html
    assert "still waiting for your yes" in owner.text(f"/items/{item}/share?m=nudge")
    assert "open till" not in owner.text(f"/items/{item}/share?m=nudge")
    fake_clock.forward(days=1)
    assert "It's open till 22 June 2026." in owner.text(f"/items/{item}/share?m=nudge")
    free = owner.extra(project, title="Free", price="", no_charge="1")
    assert "is on us this time. Just tap" in owner.text(f"/items/{free}/share")
    assert owner.get("/").status_code == 200


def test_nudge(owner):
    item = owner.extra(owner.project())
    home = owner.get("/").get_data(as_text=True)
    assert "https://wa.me/919811111111?text=" in home and f'data-nudge="/items/{item}/nudged"' in home
    response = owner.web.post(f"/items/{item}/nudged", data={"csrf": owner.csrf()})
    assert response.status_code == 204
    assert "Nudged today" in owner.text("/")


def test_nudge_without_a_phone_uses_the_send_sheet(owner):
    client = owner.client(phone="")
    item = owner.extra(owner.project(client_id=client))
    assert f'href="/items/{item}/share?m=nudge"' in owner.get("/").get_data(as_text=True)


@pytest.mark.parametrize("phone,ok", [("9811111111", True), ("098111-11111", True),
                                      ("+1 (415) 555-2671", True), ("12345", False),
                                      ("5811111111", False), ("abc", False)])
def test_phone(owner, phone, ok):
    response = owner.post("/clients/new", {"name": "n", "contact": "c", "phone": phone})
    assert (response.status_code == 303) is ok


def test_client_field_errors(owner):
    for bad in ({"email": "a@b.com,c@d.com"}, {"email": "x?subject=1@a"}, {"name": "x" * 121}):
        data = {"name": "n", "contact": "c", **bad}
        assert owner.post("/clients/new", data).status_code == 400, bad


def test_body_cap(owner):
    assert owner.post("/clients/new", {"name": "x" * 300000}).status_code == 413


@pytest.mark.parametrize("stripped", [True, False])
def test_url_prefix(make_app, stripped):
    app = make_app(PUBLIC_URL="http://localhost:8000/desk")
    web = app.test_client()
    pre = "" if stripped else "/desk"
    response = web.get(pre + "/settings")
    assert response.location == "/desk/login?next=/settings"
    assert "Path=/desk" in web.get(pre + "/login").headers["Set-Cookie"]
    web.delete_cookie("ws_anon", path="/desk")
    html = web.get(pre + "/login").get_data(as_text=True)
    assert "/desk/static/app.css" in html and 'href="/static' not in html
    assert web.get(pre + "/static/app.js").status_code == 200
    token = csrf_in(html)
    nonce = nonce_in(html)

    def as_browser(name):
        """The browser asked for /desk/..., whatever the proxy passed on: send its cookie."""
        web.set_cookie(name, web.get_cookie(name, path="/desk").value, path="/")

    as_browser("ws_anon")
    cred = make_id_token(sub="sub-kite", email="kite@example.com", nonce=nonce)
    response = web.post(pre + "/login", data={"csrf": token, "nonce": nonce, "credential": cred},
                        base_url="http://localhost:8000")
    assert response.status_code == 303
    as_browser("ws_session")
    page = web.get(pre + "/setup").get_data(as_text=True)
    done = web.post(pre + "/setup", data={"csrf": csrf_in(page), "business_name": "K",
                                          "phone": "9800000000", "gst_mode": "excluding"})
    assert done.location == "/desk/"
    home = web.get(pre + "/").get_data(as_text=True)
    assert not re.search(r'(href|action|src)="/(?!desk/|desk")', home)
    sent = web.post(pre + "/extras/new", data={
        "csrf": csrf_in(web.get(pre + "/extras/new").get_data(as_text=True)), "project": "new",
        "client_name": "c", "contact": "c", "project_title": "p", "agreed_price": "1",
        "title": "t", "price": "1"})
    share = web.get(pre + sent.location[len("/desk"):]).get_data(as_text=True)
    assert 'value="http://localhost:8000/desk/c/' in share


def test_proxy_hops(make_app):
    app = make_app(PROXY_HOPS="1")
    web = app.test_client()
    html = web.get("/login").get_data(as_text=True)
    token = csrf_in(html)
    seen = []
    app.after_request_funcs.setdefault(None, []).append(
        lambda r: (seen.append(__import__("flask").request.remote_addr), r)[1])
    web.post("/login", data={"csrf": token, "nonce": nonce_in(html), "credential": "bad"},
             headers={"X-Forwarded-For": "1.2.3.4, 5.6.7.8"})
    assert seen[-1] == "5.6.7.8"


@pytest.mark.parametrize("name,value", [
    ("PUBLIC_URL", "ftp://x"), ("PROXY_HOPS", "two"), ("APP_TZ", "Mars/Base"), ("OPEN_SIGNUP", "yes"),
    ("SIGNUP_CODES", "ab:x"), ("SIGNUP_CODES", "GOODCODE:none"), ("PLANS_JSON", "{}"),
    ("PLANS_JSON", "nope"), ("BACKUP_DAYS", "0"), ("BIND", "x"), ("WEB_WORKERS", "0"),
])
def test_bad_settings_stop_start_up(tmp_path, name, value):
    from app import create_app
    with pytest.raises(SystemExit) as stop:
        create_app({"DATA_DIR": str(tmp_path), name: value})
    assert name in str(stop.value) and "\n" not in str(stop.value)


def capture_logs():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    for name in ("app.requests", "app", ""):
        logging.getLogger(name).addHandler(handler)
    return stream, handler


def test_logs_hold_nothing_typed(app, owner, monkeypatch, caplog):
    from app import items
    stream, handler = capture_logs()
    try:
        project = owner.project(title="SECRETTITLE")
        item = owner.extra(project, title="SECRETEXTRA")
        link = owner.link(item)
        client = visit(owner, item)
        client.ask("SECRETQUESTION")

        def boom(*args, **kwargs):
            raise ValueError("SECRETINERROR")

        monkeypatch.setattr(items, "decline", boom)
        assert client.decline("SECRETREASON").status_code == 500
        owner.get("/clients?q=SECRETQUERY")
        logged = stream.getvalue() + caplog.text
    finally:
        for name in ("app.requests", "app", ""):
            logging.getLogger(name).removeHandler(handler)
    assert "SECRET" not in logged
    assert link.rsplit("/", 1)[1] not in logged
    assert "/c/<token>/decline" in logged and "ValueError" in logged
    line = json.loads(stream.getvalue().splitlines()[-1])
    assert set(line) == {"time", "ip", "workspace", "route", "status", "ms"}


def test_no_literal_words_in_templates():
    for file in (APP / "templates").glob("*.html"):
        text = file.read_text()
        text = re.sub(r"\{% block width %\}.*?\{% endblock %\}", " ", text)  # class names
        text = re.sub(r"\{#.*?#\}|\{%.*?%\}|\{\{.*?\}\}", " ", text, flags=re.S)
        assert not re.search(r'\s(placeholder|aria-label|title|alt)="[^"]*[A-Za-z]', text), file.name
        text = re.sub(r"<[^<>]*>", " ", text)
        text = re.sub(r"&[a-z]+;", " ", text)
        assert not re.search(r"[A-Za-z]", text), (file.name, re.findall(r"[A-Za-z]+", text))


def test_name_only_in_brand():
    hits = [f.name for f in APP.rglob("*") if f.is_file() and "__pycache__" not in f.parts
            and "vachandesk" in f.read_text(errors="ignore").lower()]
    assert hits == ["brand.py"]


def test_every_text_key_in_templates_exists():
    from app.text import TEXT
    used = set()
    for file in list((APP / "templates").glob("*.html")) + list(APP.glob("*.py")):
        used |= set(re.findall(r"""\bt\(\s*['"]([a-z0-9_.]+)['"]\s*[,)]""", file.read_text()))
    assert not used - set(TEXT), used - set(TEXT)


def test_stylesheet_tokens_match_the_design():
    design = (APP.parent / "design" / "tokens.css").read_text().split("*/", 1)[1]
    assert (APP / "static" / "tokens.css").read_text().split("*/", 1)[1] == design


def test_timeline_keeps_the_steps_of_one_second_in_order():
    at = 1781929800
    row = {"id": 1, "title": "Page", "kind": "extra", "status": "approved",
           "sent_at": at, "closed_at": at, "created_at": at}
    question = {"item_id": 1, "asked_at": at, "replied_at": at}
    events = timeline([row], {1: at}, [question])
    assert [e[1] for e in events] == ["billed", "approved", "replied", "asked", "sent"]


def test_footer_maker_on_every_kind_of_page(app, owner):
    from app.text.en import TEXT
    line = TEXT["footer.maker"]
    project = owner.project()
    waiting = owner.extra(project, title="Waiting one")
    anon = app.test_client()
    pages = (
        (anon, "/welcome"),
        (owner.web, "/"),
        (owner.web, "/no/such/page"),
        (anon, owner.link(waiting)),
    )
    for web, path in pages:
        html = web.get(path).get_data(as_text=True)
        assert html.count(line) == 1, path
