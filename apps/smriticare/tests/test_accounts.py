"""Google sign-up, login, sessions, invites, removal and account display name (A1, A9, A13)."""
import pytest

from conftest import Browser, text


@pytest.mark.parametrize("codes, code", [("CARD-1:clinic", ""), ("CARD-1:clinic", "CARD-2"), ("", "CARD-1")])
def test_closed_sign_up_needs_a_valid_code(make_app, codes, code):
    browser = Browser(make_app(OPEN_SIGNUP="0", SIGNUP_CODES=codes))
    creds = browser.google_creds("/login", login="meera")
    assert browser.post("/login", creds).status_code == 303
    response = browser.post("/login/finish", {
        "display_name": "Meera", "family_name": "K", "consent": "1", "code": code})
    assert response.status_code == 400 and "This sign-up code did not work" in text(response)
    for table in ("families", "users", "sessions"):
        assert browser.value(f"SELECT COUNT(*) FROM {table}") == 0


def test_a_valid_code_works_and_stores_its_channel(make_app):
    app = make_app(OPEN_SIGNUP="0", SIGNUP_CODES="CARD-1:clinic,CARD-2:pharmacy")
    browser = Browser(app)
    assert "New families need a code" in browser.page("/welcome")
    browser.signup(code="card-2")
    assert browser.value("SELECT channel FROM families") == "pharmacy"


def test_open_sign_up_ignores_an_unknown_code(make_app):
    browser = Browser(make_app(SIGNUP_CODES="CARD-1:clinic")).signup(code="OLD-CARD")
    assert browser.value("SELECT channel FROM families") == "none"


def test_consent_is_stored(owner):
    user = owner.sql("SELECT * FROM users")[0]
    assert user["consent_version"] and user["consented_at"]
    assert user["google_sub"] == "sub-meera"
    assert user["email"] == "meera@example.test"


def test_login_logout(owner, app):
    other = Browser(app)
    assert other.login("meera").status_code == 303
    assert other.page("/")
    other.ok("/logout")
    assert other.get("/").headers["Location"] == "/welcome"


def test_next_only_goes_to_this_site(owner, app):
    for target, expected in [("/people", "/people"), ("https://evil.example/", "/"), ("//evil.example", "/"),
                             ("/\\evil.example", "/"), ("/a\nb", "/")]:
        browser = Browser(app)
        response = browser.login("meera", next_url=target)
        assert response.headers["Location"] == expected, target


def family_of_two(owner, app):
    member = Browser(app)
    assert member.join(owner.invite()).status_code == 303
    return member


def test_removed_members_session_stops_at_once(owner, app):
    member = family_of_two(owner, app)
    assert "You have joined the family file." in member.page("/")
    user = member.value("SELECT id FROM users WHERE google_sub='sub-rohan'")
    assert "logged out at once" in owner.page(f"/family/members/{user}/remove")
    owner.ok(f"/family/members/{user}/remove")
    response = member.get("/")
    assert response.status_code == 303 and response.headers["Location"] == "/welcome"
    assert member.get("/people").headers["Location"] == "/login?next=/people"
    assert "You have been logged out" in member.page("/login")


def test_owner_cannot_be_removed_and_members_cannot_manage(owner, app):
    member = family_of_two(owner, app)
    boss = owner.value("SELECT id FROM users WHERE role='owner'")
    owner.ok(f"/family/members/{boss}/remove", status=409)
    mine = owner.value("SELECT id FROM users WHERE google_sub='sub-rohan'")
    person = owner.add_person()
    for path in ("/family/rename", "/family/invites", f"/family/members/{mine}/remove",
                 "/family/delete", f"/people/{person}/delete"):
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


def test_logged_in_caller_is_told_to_log_out(owner):
    token = owner.invite()
    assert "log out first" in owner.page(f"/join/{token}")
    assert owner.join(token, "other").status_code == 200
    assert owner.value("SELECT COUNT(*) FROM users") == 1


def test_display_name(owner):
    owner.ok("/account", {"display_name": "Meera K"})
    assert "Meera K" in owner.page("/family")
