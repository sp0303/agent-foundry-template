"""K10 and the rest of signing in."""
import re

import pytest

from app import auth
from conftest import Owner, csrf_in, text_of


def signup(app, web=None, **form):
    web = web or app.test_client()
    data = {"csrf": csrf_in(web.get("/signup").get_data(as_text=True)), "login_name": "kite",
            "password": "correct horse", **form}
    return web, web.post("/signup", data=data)


def count(app, table):
    from app import db
    conn = db.connect(db.path(app.config["DATA_DIR"]))
    n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    conn.close()
    return n


@pytest.mark.parametrize("codes,sent", [
    ("GOODCODE:meetup", ""), ("GOODCODE:meetup", "BADCODE"), ("", ""), ("", "GOODCODE"),
])
def test_closed_signup_leaves_no_rows(make_app, codes, sent):
    app = make_app(OPEN_SIGNUP="0", SIGNUP_CODES=codes)
    _web, response = signup(app, code=sent)
    assert response.status_code == 400 and "That code doesn't work" in text_of(response)
    assert count(app, "workspaces") == 0 and count(app, "sessions") == 0


def test_valid_code_stores_its_channel(make_app):
    app = make_app(OPEN_SIGNUP="0", SIGNUP_CODES="GOODCODE:meetup,OTHER-1:ads")
    assert 'value="GOODCODE"' in app.test_client().get("/signup?code=GOODCODE").get_data(as_text=True)
    _web, response = signup(app, code="goodcode")
    assert response.status_code == 200
    from app import cli
    assert cli.report_rows(app.config["DATA_DIR"])[0][:2] == ("meetup", 1)


def test_open_signup_unknown_code_is_none(app):
    signup(app, code="whatever")
    from app import cli
    assert cli.report_rows(app.config["DATA_DIR"])[0][:2] == ("none", 1)


@pytest.mark.parametrize("form,message", [
    ({"login_name": "ab"}, "Use 3 to 30"), ({"login_name": "a b c"}, "Use 3 to 30"),
    ({"password": "short"}, "Use 8 to 128"), ({"password": "x" * 129}, "Use 8 to 128"),
    ({"login_name": "longname1", "password": "LongName1"}, "can't be your login name"),
])
def test_signup_rules(app, form, message):
    _web, response = signup(app, **form)
    assert response.status_code == 400 and message in text_of(response)
    assert count(app, "workspaces") == 0


def test_name_taken_case_insensitive(app):
    signup(app, login_name="Kite")
    _web, response = signup(app, login_name="KITE")
    assert response.status_code == 400 and "taken" in text_of(response)


def login(app, name="kite", password="correct horse", web=None, **extra):
    web = web or app.test_client()
    token = csrf_in(web.get("/login").get_data(as_text=True))
    return web, web.post("/login", data={"csrf": token, "login_name": name, "password": password,
                                         **extra})


def test_login_same_message_and_next(app, owner):
    for name, password in (("kite", "wrong password"), ("nobody", "correct horse")):
        _web, response = login(app, name, password)
        assert response.status_code == 400
        assert "Login name or password isn't right." in text_of(response)
    web, response = login(app, "KITE", next="/settings?a=1")
    assert response.location == "/settings?a=1" and web.get("/settings").status_code == 200
    for bad in ("//evil.example", "https://evil.example", "/\\evil", "/a\nb", "evil"):
        _web, response = login(app, next=bad)
        assert response.location == "/", bad


def test_must_set_up_the_business_first(app):
    web, _ = signup(app)
    for path in ("/", "/clients", "/extras/new", "/settings"):
        assert web.get(path).location == "/setup"


def recover(app, code, password="brand new password", name="kite"):
    web = app.test_client()
    token = csrf_in(web.get("/recover").get_data(as_text=True))
    return web, web.post("/recover", data={"csrf": token, "login_name": name, "code": code,
                                           "password": password})


def test_recover_rotates_code_and_ends_sessions(app, owner):
    assert re.fullmatch(r"([2-9A-HJKMNP-TV-Z]{4}-){4}[2-9A-HJKMNP-TV-Z]{4}", owner.recovery)
    _web, response = recover(app, "AAAA-AAAA-AAAA-AAAA-AAAA")
    assert response.status_code == 400
    _web, response = recover(app, owner.recovery, name="nobody")
    assert response.status_code == 400
    web, response = recover(app, owner.recovery.lower().replace("-", " "))
    assert response.status_code == 200 and web.get("/").status_code == 200
    assert owner.get("/").status_code == 303  # the old session is gone
    _web, again = recover(app, owner.recovery)
    assert again.status_code == 400
    assert login(app, password="brand new password")[1].status_code == 303


def test_change_password_ends_other_sessions(app, owner):
    other, _ = login(app)
    assert owner.post("/settings/password", {"current": "nope", "password": "another pass"}).status_code == 400
    assert owner.post("/settings/password", {"current": owner.password, "password": "x"}).status_code == 400
    owner.ok(owner.post("/settings/password", {"current": owner.password, "password": "another pass"}))
    assert owner.get("/").status_code == 200 and other.get("/").status_code == 303


def test_new_recovery_code_needs_password(app, owner):
    assert owner.post("/settings/recovery-code", {"password": "no"}).status_code == 400
    response = owner.post("/settings/recovery-code", {"password": owner.password})
    fresh = re.search(r'id="recovery-code">([^<]+)<', response.get_data(as_text=True)).group(1)
    assert fresh != owner.recovery
    assert recover(app, owner.recovery)[1].status_code == 400
    assert recover(app, fresh)[1].status_code == 200


def test_reset_owner_command(app, owner):
    result = app.test_cli_runner().invoke(args=["reset-owner", "KITE"])
    code = result.output.split(": ")[1].strip()
    assert owner.get("/").status_code == 303
    assert recover(app, code)[1].status_code == 200
    assert app.test_cli_runner().invoke(args=["reset-owner", "nobody"]).exit_code == 1


def test_login_throttle(app, owner, fake_clock):
    codes = [login(app, password="wrong wrong")[1].status_code for _ in range(9)]
    assert codes == [400] * 8 + [429]
    assert login(app)[1].status_code == 429  # even the right one now
    assert recover(app, "x")[1].status_code == 429  # shared with recovery
    fake_clock.forward(seconds=901)
    assert login(app)[1].status_code == 303


def test_name_throttle_across_addresses(app, owner):
    def attempt(n):
        web = app.test_client()
        web.environ_base["REMOTE_ADDR"] = f"10.0.{n}.1"
        return login(app, password="wrong wrong", web=web)[1].status_code
    codes = [attempt(n) for n in range(51)]
    assert codes == [400] * 50 + [429]


def test_ip_throttle_across_names(app):
    codes = [login(app, name=f"name{n}")[1].status_code for n in range(61)]
    assert codes == [400] * 60 + [429]


def test_successful_logins_are_not_counted(app, owner):
    assert [login(app)[1].status_code for _ in range(12)] == [303] * 12


def test_password_confirmations_are_throttled(owner):
    codes = [owner.post("/settings/recovery-code", {"password": "no"}).status_code
             for _ in range(9)]
    assert codes == [400] * 8 + [429]


def test_signup_throttle(app):
    codes = [signup(app, login_name=f"user{n}")[1].status_code for n in range(11)]
    assert codes == [200] * 10 + [429]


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


def test_stored_secrets_are_hashed(app, owner):
    cookie = owner.web.get_cookie("ws_session").value
    assert owner.one("SELECT token_hash FROM sessions") == auth.digest(cookie)
    assert owner.one("SELECT password_hash FROM workspaces").startswith("pbkdf2:")
    assert owner.recovery not in str(owner.one("SELECT * FROM workspaces"))


def test_default_hash_is_scrypt(tmp_path):
    from app import create_app
    app = create_app({"DATA_DIR": str(tmp_path)})
    assert app.config["PASSWORD_HASH_METHOD"] == "scrypt:32768:8:3"
