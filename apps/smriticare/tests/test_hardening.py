"""Findings of the security review: races, slow and large bodies, lock-out, exports,
restore, clean-up and odd input."""
import io
import os
import re
import threading
from pathlib import Path

import pytest

from conftest import PASSWORD, PDF, Browser, text
from smriticare import auth

NEW = "a brand new password"


def interleave(monkeypatch, competitor):
    """Run `competitor` right after the first password check and before its write."""
    real = auth.check_password_hash
    state = {"fired": False, "errors": []}

    def check(stored, password):
        result = real(stored, password)
        if not state["fired"]:
            state["fired"] = True

            def run():
                try:
                    competitor()
                except BaseException as error:  # reported by the assert below
                    state["errors"].append(error)

            thread = threading.Thread(target=run)
            thread.start()
            thread.join()
        return result

    monkeypatch.setattr(auth, "check_password_hash", check)
    return state


def logged_in(browser):
    return browser.get("/account").status_code == 200


def sessions(browser, login):
    return browser.value("SELECT COUNT(*) FROM sessions s JOIN users u ON u.id=s.user_id WHERE u.login_name=?",
                         login)


def works(app, login, password):
    return Browser(app).login(login, password).status_code == 303


def cli_temporary(app, login="meera"):
    result = app.test_cli_runner().invoke(args=["reset-owner", login])
    assert result.exit_code == 0, result.output
    return re.search(r"Temporary password: (\S+)", result.output)[1]


# --- H1: an old password must not survive a change that races with it ---------

def test_login_racing_a_password_change_gets_no_session(owner, app, monkeypatch):
    thief = Browser(app)
    state = interleave(monkeypatch, lambda: owner.ok("/account/password",
                                                     {"current": PASSWORD, "password": NEW}))
    response = thief.login("meera", PASSWORD)
    assert state["fired"] and not state["errors"]
    assert response.status_code == 400 and not logged_in(thief)
    assert sessions(owner, "meera") == 1


def test_login_racing_a_recovery_gets_no_session(owner, app, monkeypatch):
    thief, rescuer = Browser(app), Browser(app)
    state = interleave(monkeypatch, lambda: rescuer.ok(
        "/recover", {"login_name": "meera", "code": owner.recovery_code, "password": NEW}, status=200))
    response = thief.login("meera", PASSWORD)
    assert state["fired"] and not state["errors"]
    assert response.status_code == 400 and not logged_in(thief)


def test_login_racing_reset_owner_gets_no_session(owner, app, monkeypatch):
    thief = Browser(app)
    state = interleave(monkeypatch, lambda: cli_temporary(app))
    response = thief.login("meera", PASSWORD)
    assert state["fired"] and not state["errors"]
    assert response.status_code == 400 and not logged_in(thief)


def test_password_change_racing_an_owner_reset_changes_nothing(owner, app, monkeypatch):
    member = Browser(app)
    member.join(owner.invite(), "rohan")
    user_id = owner.value("SELECT id FROM users WHERE login_name='rohan'")
    given = {}

    def reset():
        response = owner.ok(f"/family/members/{user_id}/reset-password", status=200)
        given["temporary"] = re.search(r'id="temp">([^<]+)<', text(response))[1].strip()

    state = interleave(monkeypatch, reset)
    response = member.post("/account/password", {"current": PASSWORD, "password": NEW})
    assert state["fired"] and not state["errors"]
    assert response.headers["Location"] == "/login" and not logged_in(member)
    assert not works(app, "rohan", NEW)
    assert works(app, "rohan", given["temporary"])


def test_password_change_racing_reset_owner_changes_nothing(owner, app, monkeypatch):
    given = {}
    state = interleave(monkeypatch, lambda: given.update(temporary=cli_temporary(app)))
    response = owner.post("/account/password", {"current": PASSWORD, "password": NEW})
    assert state["fired"] and not state["errors"]
    assert response.headers["Location"] == "/login"
    assert not works(app, "meera", NEW) and works(app, "meera", given["temporary"])


def test_new_recovery_code_racing_reset_owner_is_refused(owner, app, monkeypatch):
    state = interleave(monkeypatch, lambda: cli_temporary(app))
    owner.value("SELECT 1")
    after = {}
    monkey_response = owner.post("/account/recovery-code", {"password": PASSWORD})
    assert state["fired"] and not state["errors"]
    after["hash"] = owner.value("SELECT recovery_hash FROM users WHERE login_name='meera'")
    assert monkey_response.status_code == 303
    assert 'id="code"' not in text(monkey_response)


# --- H2: large bodies are refused early ---------------------------------------

def test_form_routes_refuse_a_large_body(owner, app):
    big = "x" * (2 * 1024 * 1024)
    assert Browser(app).post("/login", {"login_name": big}).status_code == 413
    person = owner.add_person()
    assert owner.post(f"/people/{person}/questions", {"text": big}).status_code == 413
    owner.upload(person, PDF + b"x" * (3 * 1024 * 1024))  # uploads keep their own, higher cap


# --- M1: one address cannot lock someone out -----------------------------------

def attempt(app, ip, password="wrong password here", path="/login", **extra):
    data = {"login_name": "meera", "password": password, **extra}
    return Browser(app).post(path, data, environ_overrides={"REMOTE_ADDR": ip}).status_code


def test_one_address_cannot_lock_a_login(owner, app):
    codes = [attempt(app, "203.0.113.1") for _ in range(80)]
    assert codes[:8] == [400] * 8 and set(codes[8:]) == {429}
    assert attempt(app, "198.51.100.7", PASSWORD) == 303


def test_distributed_guessing_is_still_stopped_and_recovery_is_separate(owner, app):
    for host in range(7):
        for _ in range(8):
            attempt(app, f"203.0.113.{host}")
    assert attempt(app, "198.51.100.7", PASSWORD) == 429
    assert attempt(app, "198.51.100.8", NEW, "/recover", code=owner.recovery_code) == 200
    for host in range(7):
        for _ in range(8):
            attempt(app, f"192.0.2.{host}", NEW, "/recover", code="WRONG")
    assert attempt(app, "198.51.100.9", NEW, "/recover", code="WRONG") == 429


def test_ipv6_is_throttled_by_its_64(owner, app):
    for n in range(8):
        assert attempt(app, f"2001:db8:1:2::{n + 1}") == 400
    assert attempt(app, "2001:db8:1:2:ffff::9") == 429
    assert attempt(app, "2001:db8:1:3::1") == 400


# --- M2: exports and records are bounded ---------------------------------------

def test_one_export_at_a_time_per_family(owner, app):
    other = Browser(app).signup("other", "Rao")
    first = owner.get("/family/export", buffered=False)
    assert first.status_code == 200
    assert owner.get("/family/export").status_code == 429
    assert other.get("/family/export").status_code == 200
    first.close()
    assert owner.get("/family/export").status_code == 200
    assert not list((Path(app.config["DATA_DIR"]) / "tmp").iterdir())


def test_export_keeps_the_disk_floor(owner, app):
    owner.upload(owner.add_person())
    app.config["MIN_FREE_MB"] = 10**8
    assert owner.get("/family/export").status_code == 507
    assert not list((Path(app.config["DATA_DIR"]) / "tmp").glob("*.zip"))
    app.config["MIN_FREE_MB"] = 0
    assert owner.get("/family/export").status_code == 200  # the lock was released


def test_text_rows_per_family_are_limited(make_app, now):
    owner = Browser(make_app(MAX_RECORDS=3)).signup()
    person = owner.add_person()
    for n in range(3):
        owner.add_question(person, f"question {n}")
    response = owner.post(f"/people/{person}/questions", {"text": "one more", "form_key": "a" * 32})
    assert response.status_code == 409 and "as many records" in text(response)
    assert owner.value("SELECT COUNT(*) FROM questions") == 3


# --- M3: a restore must not revive access --------------------------------------

def test_end_sessions_logs_everyone_out_and_withdraws_invites(owner, app):
    member = Browser(app)
    member.join(owner.invite(), "rohan")
    token = owner.invite()
    result = app.test_cli_runner().invoke(args=["end-sessions"])
    assert result.exit_code == 0, result.output
    assert not logged_in(owner) and not logged_in(member)
    assert Browser(app).get(f"/join/{token}").status_code == 410


# --- low ----------------------------------------------------------------------

def test_clean_up_keeps_a_new_upload_in_an_unknown_folder(app):
    folder = Path(app.config["DATA_DIR"]) / "uploads" / "999"
    folder.mkdir()
    (folder / "new.pdf").write_bytes(PDF)
    (folder / "old.pdf").write_bytes(PDF)
    os.utime(folder / "old.pdf", (1, 1))
    assert app.test_cli_runner().invoke(args=["init"]).exit_code == 0
    assert (folder / "new.pdf").exists() and not (folder / "old.pdf").exists()


HUGE = "9" * 30


def test_odd_numbers_never_cause_an_error_page(owner, app, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, morning="1")
    visit = owner.add_visit(person, now.day())
    doctor = owner.value("SELECT id FROM doctors")
    for value in ("²", HUGE, "١" * 25):
        cases = [
            (f"/medicines/{medicine}/stop", {"seen": value, "date": now.day()}),
            (f"/visits/{visit}/wrap-up/medicines",
             {"changed_any": "yes", f"med-{medicine}-action": "stopped", f"med-{medicine}-seen": value,
              "form_key": "1" * 32}),
            (f"/visits/{visit}/wrap-up/medicines", {f"med-{value}-action": "stopped", "form_key": "2" * 32}),
            (f"/visits/{visit}/wrap-up/answers", {f"answer-{value}": "x"}),
            (f"/visits/{visit}/reports", {"report": value}),
            (f"/doctors/{doctor}/edit", {"merge": value}),
            (f"/visits/{visit}/edit", {"doctor": value, "visit_date": now.day()}),
            ("/people/new", {"name": "N", "birth_year": value, "adult": "1", "consent_basis": "patient_agreed",
                             "form_key": "3" * 32}),
        ]
        for path, data in cases:
            assert owner.post(path, data).status_code < 500, (path, data)
        assert owner.get(f"/people/{person}/medicines/new?from={value}").status_code == 404
    for path in (f"/people/{HUGE}", f"/visits/{HUGE}/brief", f"/reports/{HUGE}/file"):
        assert owner.get(path).status_code == 404
    assert owner.post(f"/family/invites/{HUGE}/delete").status_code == 404
