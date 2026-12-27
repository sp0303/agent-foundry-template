"""Sign-in, codes, next, throttle, sessions and logout."""
import pytest

from app import auth, db
from conftest import csrf_in, make_id_token, nonce_in, text_of


def login_with_google(app, sub="sub-kite", email=None, name="Kite", code="", web=None, **extra):
    web = web or app.test_client()
    path = f"/login?code={code}" if code else "/login"
    html = web.get(path).get_data(as_text=True)
    csrf = csrf_in(html)
    nonce = nonce_in(html)
    tok = make_id_token(sub=sub, email=email or f"{sub}@example.com", name=name, nonce=nonce)
    data = {"csrf": csrf, "nonce": nonce, "credential": tok, **extra}
    if code:
        data["code"] = code
    return web, web.post("/login", data=data)


def count(app, table):
    from conftest import whole
    with whole(app) as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


@pytest.mark.parametrize("codes,sent", [
    ("GOODCODE:meetup", ""), ("GOODCODE:meetup", "BADCODE"), ("", ""), ("", "GOODCODE"),
])
def test_closed_signup_leaves_no_rows(make_app, codes, sent):
    app = make_app(OPEN_SIGNUP="0", SIGNUP_CODES=codes)
    _web, response = login_with_google(app, code=sent)
    assert response.status_code == 400 and "That code doesn't work" in text_of(response)
    assert count(app, "workspaces") == 0 and count(app, "sessions") == 0


def test_valid_code_stores_its_channel(make_app):
    app = make_app(OPEN_SIGNUP="0", SIGNUP_CODES="GOODCODE:meetup,OTHER-1:ads")
    assert 'value="GOODCODE"' in app.test_client().get("/login?code=GOODCODE").get_data(as_text=True)
    _web, response = login_with_google(app, code="goodcode")
    assert response.status_code == 303
    output = app.test_cli_runner().invoke(args=["report"]).output
    assert "meetup\t1\t" in output


def test_open_signup_unknown_code_is_none(app):
    login_with_google(app, code="whatever")
    output = app.test_cli_runner().invoke(args=["report"]).output
    assert "none\t1\t" in output


def test_login_safe_next(app, owner):
    web, response = login_with_google(app, sub=owner.sub, email=owner.email, next="/settings?a=1")
    assert response.location == "/settings?a=1" and web.get("/settings").status_code == 200
    for bad in ("//evil.example", "https://evil.example", "/\\evil", "/a\nb", "evil"):
        _web, response = login_with_google(app, sub=owner.sub, email=owner.email, next=bad)
        assert response.location == "/", bad


def test_must_set_up_the_business_first(app):
    web, _ = login_with_google(app)
    for path in ("/", "/clients", "/extras/new", "/settings"):
        assert web.get(path).location == "/setup"


def test_ip_throttle_60_in_15_minutes(app, fake_clock):
    codes = []
    for _ in range(61):
        web = app.test_client()
        html = web.get("/login").get_data(as_text=True)
        resp = web.post("/login", data={"csrf": csrf_in(html), "nonce": nonce_in(html), "credential": "bad"})
        codes.append(resp.status_code)
    assert codes == [400] * 60 + [429]
    fake_clock.forward(seconds=901)
    assert login_with_google(app)[1].status_code == 303


@pytest.mark.parametrize("step_days,steps,alive", [(29, 1, True), (30, 1, False),
                                                  (29, 3, True), (29, 4, False)])
def test_session_ends(owner, fake_clock, step_days, steps, alive):
    """30 idle days, or 90 in total."""
    for _ in range(steps - 1):
        fake_clock.forward(days=step_days)
        assert owner.get("/").status_code == 200
    fake_clock.forward(days=step_days)
    assert (owner.get("/").status_code == 200) is alive


def test_logout(owner):
    owner.ok(owner.post("/logout"))
    assert owner.get("/").location == "/welcome"


def test_stored_session_token_is_hashed(app, owner):
    cookie = owner.web.get_cookie("ws_session").value
    assert owner.one("SELECT token_hash FROM sessions") == auth.digest(cookie)
    assert db.mongo(app.config)["sessions"].find_one({"_id": auth.digest(cookie)})["email"] == owner.email
