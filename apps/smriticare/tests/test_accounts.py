"""Sign-up, login, sessions, invites, removal, recovery (A1, A9, A13)."""
import re

import pytest

from conftest import PASSWORD, Browser, text

FORM = {"display_name": "Meera", "family_name": "K", "login_name": "meera", "password": PASSWORD, "consent": "1"}


@pytest.mark.parametrize("codes, code", [("CARD-1:clinic", ""), ("CARD-1:clinic", "CARD-2"), ("", "CARD-1")])
def test_closed_sign_up_needs_a_valid_code(make_app, codes, code):
    browser = Browser(make_app(OPEN_SIGNUP="0", SIGNUP_CODES=codes))
    response = browser.post("/signup", {**FORM, "code": code})
    assert response.status_code == 400 and "This sign-up code did not work" in text(response)
    for table in ("families", "users", "sessions"):
        assert browser.value(f"SELECT COUNT(*) FROM {table}") == 0


def test_a_valid_code_works_and_stores_its_channel(make_app):
    app = make_app(OPEN_SIGNUP="0", SIGNUP_CODES="CARD-1:clinic,CARD-2:pharmacy")
    browser = Browser(app)
    assert "Sign-up code" in browser.page("/signup")
    assert "New families need a code" in browser.page("/welcome")
    browser.signup(code="card-2")
    assert browser.value("SELECT channel FROM families") == "pharmacy"


def test_open_sign_up_ignores_an_unknown_code(make_app):
    browser = Browser(make_app(SIGNUP_CODES="CARD-1:clinic")).signup(code="OLD-CARD")
    assert browser.value("SELECT channel FROM families") == "none"


@pytest.mark.parametrize("change, message", [
    ({"login_name": "ab"}, "Use 3 to 30"), ({"login_name": "a b c"}, "Use 3 to 30"),
    ({"password": "short"}, "Use 10 to 128"), ({"login_name": "meera12345", "password": "Meera12345"}, "cannot be your"),
    ({"consent": ""}, "Please tick the box"), ({"family_name": " "}, "Please fill this in")])
def test_sign_up_validation_keeps_no_rows(anon, change, message):
    response = anon.post("/signup", {**FORM, **change})
    assert response.status_code == 400 and message in text(response)
    assert anon.value("SELECT COUNT(*) FROM families") == 0


def test_name_taken(owner, app):
    response = Browser(app).post("/signup", {**FORM, "login_name": "MEERA"})
    assert response.status_code == 400 and "That login name is taken" in text(response)
    assert owner.value("SELECT COUNT(*) FROM families") == 1


def test_consent_and_password_are_stored_safely(owner):
    user = owner.sql("SELECT * FROM users")[0]
    assert user["consent_version"] and user["consented_at"]
    assert PASSWORD not in user["password_hash"]
    assert owner.recovery_code not in user["recovery_hash"]
    assert len(owner.recovery_code.replace("-", "")) == 20


def test_login_logout_and_one_message_for_both_mistakes(owner, app):
    other = Browser(app)
    wrong = other.login("meera", "not the password")
    unknown = other.login("nobody", "not the password")
    assert wrong.status_code == unknown.status_code == 400
    assert "Login name or password is not right." in text(wrong) and "not right" in text(unknown)
    assert other.login("Meera").status_code == 303
    assert other.page("/")
    other.ok("/logout")
    assert other.get("/").headers["Location"] == "/welcome"


def test_next_only_goes_to_this_site(owner, app):
    for target, expected in [("/people", "/people"), ("https://evil.example/", "/"), ("//evil.example", "/"),
                             ("/\\evil.example", "/"), ("/a\nb", "/")]:
        browser = Browser(app)
        response = browser.post("/login", {"login_name": "meera", "password": PASSWORD, "next": target})
        assert response.headers["Location"] == expected, target


def family_of_two(owner, app):
    member = Browser(app)
    assert member.join(owner.invite()).status_code == 303
    return member


def test_removed_members_session_stops_at_once(owner, app):
    member = family_of_two(owner, app)
    assert "You have joined the family file." in member.page("/")
    user = member.value("SELECT id FROM users WHERE login_name='rohan'")
    assert "logged out at once" in owner.page(f"/family/members/{user}/remove")
    owner.ok(f"/family/members/{user}/remove")
    response = member.get("/")
    assert response.status_code == 303 and response.headers["Location"] == "/welcome"
    assert member.get("/people").headers["Location"] == "/login?next=/people"
    assert "You have been logged out" in member.page("/login")


def test_password_reset_ends_sessions_and_forces_a_new_password(owner, app):
    member = family_of_two(owner, app)
    user = member.value("SELECT id FROM users WHERE login_name='rohan'")
    response = owner.post(f"/family/members/{user}/reset-password")
    temporary = re.search(r'id="temp">([^<]+)<', text(response))[1]
    assert member.get("/people").headers["Location"].startswith("/login")
    member.login("rohan", temporary)
    for path in ("/", "/people", "/welcome", "/family"):
        assert member.get(path).headers["Location"] == "/account/password", path
    assert member.get("/static/app.css").status_code == 200
    member.ok("/account/password", {"current": temporary, "password": "my own new password"})
    assert member.page("/people")


def test_owner_cannot_be_removed_or_reset_and_members_cannot_manage(owner, app):
    member = family_of_two(owner, app)
    boss = owner.value("SELECT id FROM users WHERE role='owner'")
    owner.ok(f"/family/members/{boss}/remove", status=409)
    owner.ok(f"/family/members/{boss}/reset-password", status=409)
    mine = owner.value("SELECT id FROM users WHERE login_name='rohan'")
    person = owner.add_person()
    for path in ("/family/rename", "/family/invites", f"/family/members/{mine}/remove",
                 f"/family/members/{mine}/reset-password", "/family/delete", "/account/recovery-code",
                 f"/people/{person}/delete"):
        assert member.post(path).status_code == 403, path
    assert "Invite someone" not in member.page("/family")


def test_used_invite_cannot_be_used_again(owner, app):
    token = owner.invite()
    Browser(app).join(token)
    second = Browser(app)
    response = second.get(f"/join/{token}")
    assert response.status_code == 410 and "Kulkarni" not in text(response)
    assert second.join(token, "asha").status_code == 410
    assert second.value("SELECT COUNT(*) FROM users") == 2


def test_invite_expires_after_seven_days(owner, app, now):
    token = owner.invite()
    now.advance(days=7, seconds=-1)
    assert Browser(app).get(f"/join/{token}").status_code == 200
    now.advance(seconds=1)
    late = Browser(app)
    assert late.get(f"/join/{token}").status_code == 410
    assert late.join(token).status_code == 410
    assert late.value("SELECT COUNT(*) FROM users") == 1


def test_withdrawn_invite(owner, app):
    token = owner.invite()
    owner.ok(f"/family/invites/{owner.value('SELECT id FROM invites')}/delete")
    assert Browser(app).join(token).status_code == 410


def test_taken_name_keeps_the_invite_valid(owner, app):
    token = owner.invite()
    response = Browser(app).join(token, "meera")
    assert response.status_code == 400 and "That login name is taken" in text(response)
    assert Browser(app).join(token, "rohan").status_code == 303


def test_logged_in_caller_is_told_to_log_out(owner):
    token = owner.invite()
    assert "log out first" in owner.page(f"/join/{token}")
    assert owner.join(token, "other").status_code == 200
    assert owner.value("SELECT COUNT(*) FROM users") == 1


def test_recovery_code_sets_password_once(owner, app):
    code = owner.recovery_code
    stranger = Browser(app)
    bad = stranger.post("/recover", {"login_name": "meera", "code": "AAAA-AAAA", "password": "another password"})
    assert bad.status_code == 400 and "Those details did not match." in text(bad)
    weak = stranger.post("/recover", {"login_name": "meera", "code": code, "password": "short"})
    assert weak.status_code == 400 and "Use 10 to 128" in text(weak)
    good = stranger.post("/recover", {"login_name": "meera", "code": code.lower().replace("-", " "),
                                      "password": "another password"})
    assert good.status_code == 200 and 'id="code"' in text(good)
    assert stranger.page("/")
    assert owner.get("/people").status_code == 303  # the old session ended
    again = Browser(app).post("/recover", {"login_name": "meera", "code": code, "password": "third password"})
    assert again.status_code == 400
    assert Browser(app).login("meera", "another password").status_code == 303


def test_change_password_ends_other_sessions(owner, app):
    other = Browser(app)
    other.login("meera")
    owner.ok("/account/password", {"current": "wrong password", "password": "a new password here"}, status=400)
    owner.ok("/account/password", {"current": PASSWORD, "password": "a new password here"})
    assert owner.page("/people") and other.get("/people").status_code == 303


def test_new_recovery_code_needs_the_password(owner):
    owner.ok("/account/recovery-code", {"password": "nope nope nope"}, status=400)
    old = owner.value("SELECT recovery_hash FROM users")
    owner.ok("/account/recovery-code", {"password": PASSWORD}, status=200)
    assert owner.value("SELECT recovery_hash FROM users") != old


def test_display_name(owner):
    owner.ok("/account", {"display_name": "Meera K"})
    assert "Meera K" in owner.page("/family")
