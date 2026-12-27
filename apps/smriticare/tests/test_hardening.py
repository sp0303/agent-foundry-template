"""Findings of the security review: confirmation tokens, large bodies, address limits,
exports, restore, clean-up and odd input."""
import os
from pathlib import Path

from conftest import PDF, Browser, sign_google_token, text


def logged_in(browser):
    return browser.get("/account").status_code == 200


# --- H1: destructive confirmation requires a fresh token for this owner -------

def test_delete_family_refuses_other_person_old_or_reused_google_token(owner, app):
    # 1. Another person's valid Google token is refused.
    other_creds = owner.google_creds("/family/delete", login="other", sub="sub-other", email="other@example.test")
    resp_other = owner.post("/family/delete", {"family_name": "Kulkarni", **other_creds})
    assert resp_other.status_code == 400
    assert logged_in(owner) and owner.value("SELECT COUNT(*) FROM families") == 1

    # 2. Reusing an already-consumed nonce is refused.
    resp_reused = owner.post("/family/delete", {"family_name": "Kulkarni", **other_creds})
    assert resp_reused.status_code == 400
    assert logged_in(owner) and owner.value("SELECT COUNT(*) FROM families") == 1

    # 3. An expired Google token for the owner is refused.
    nonce = owner.nonce("/family/delete")
    expired = sign_google_token(nonce, sub="sub-meera", email="meera@example.test", exp_offset=-60)
    resp_old = owner.post("/family/delete", {"family_name": "Kulkarni", "nonce": nonce, "credential": expired})
    assert resp_old.status_code == 400
    assert logged_in(owner) and owner.value("SELECT COUNT(*) FROM families") == 1

    # 4. A fresh Google token for the owner deletes the family and ends the session.
    fresh_creds = owner.google_creds("/family/delete", login="meera")
    resp_ok = owner.ok("/family/delete", {"family_name": "Kulkarni", **fresh_creds})
    assert resp_ok.headers["Location"] == "/goodbye"
    assert not logged_in(owner) and owner.value("SELECT COUNT(*) FROM families") == 0


# --- H2: large bodies are refused early ---------------------------------------

def test_form_routes_refuse_a_large_body(owner, app):
    big = "x" * (2 * 1024 * 1024)
    assert Browser(app).post("/login", {"credential": big}).status_code == 413
    person = owner.add_person()
    assert owner.post(f"/people/{person}/questions", {"text": big}).status_code == 413
    owner.upload(person, PDF + b"x" * (3 * 1024 * 1024))  # uploads keep their own, higher cap


# --- M1: one address cannot lock someone out -----------------------------------

def attempt(app, ip, path="/login", **extra):
    data = {"nonce": "bad", "credential": "bad", **extra}
    return Browser(app).post(path, data, environ_overrides={"REMOTE_ADDR": ip}).status_code


def test_one_address_cannot_lock_a_login(owner, app):
    codes = [attempt(app, "203.0.113.1") for _ in range(65)]
    assert codes[:60] == [400] * 60 and set(codes[60:]) == {429}
    other = Browser(app)
    creds = other.google_creds("/login", login="meera")
    assert other.post("/login", creds, environ_overrides={"REMOTE_ADDR": "198.51.100.7"}).status_code == 303


def test_ipv6_is_throttled_by_its_64(owner, app):
    for n in range(60):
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
