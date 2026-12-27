"""Google login verification, nonces, pending sign-ups, invites, CSP headers and logging."""
import logging
import threading
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from conftest import _TEST_PRIVATE_KEY, TEST_CLIENT_ID, Browser, sign_google_token, text
from smriticare import auth, db, google


def _bad_token(nonce, **kwargs):
    return sign_google_token(nonce, **kwargs)


def test_wrong_audience_issuer_signature_algorithm_expired_unverified(app):
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    browser = Browser(app)
    cases = [
        {"aud": "wrong-client-id"},
        {"iss": "https://evil.example"},
        {"key": other_key},
        {"algorithm": "HS256", "key": "secret-hmac-key-long-enough-for-hs256"},
        {"exp_offset": -120},
        {"email_verified": False},
        {"sub": ""},
    ]
    for case in cases:
        n = browser.nonce("/login")
        cred = _bad_token(n, **case)
        resp = browser.post("/login", {"nonce": n, "credential": cred})
        assert resp.status_code == 400, case
        assert browser.value("SELECT COUNT(*) FROM families") == 0

    # Algorithm 'none'
    n = browser.nonce("/login")
    now = int(time.time())
    unsigned = jwt.encode(
        {"iss": "https://accounts.google.com", "aud": TEST_CLIENT_ID, "sub": "sub-none",
         "email": "none@example.test", "email_verified": True, "nonce": n, "iat": now, "exp": now + 300},
        key="",
        algorithm="none",
    )
    assert browser.post("/login", {"nonce": n, "credential": unsigned}).status_code == 400


def test_missing_used_or_other_browser_nonce_refused(app):
    b1 = Browser(app)
    b2 = Browser(app)

    # Missing nonce
    n1 = b1.nonce("/login")
    cred_no_nonce = sign_google_token(None)
    assert b1.post("/login", {"nonce": n1, "credential": cred_no_nonce}).status_code == 400

    # Another browser's nonce
    n2 = b2.nonce("/login")
    cred_b2 = sign_google_token(n2, sub="sub-b2", email="b2@example.test")
    assert b1.post("/login", {"nonce": n2, "credential": cred_b2}).status_code == 400

    # Used nonce (replay)
    n3 = b1.nonce("/login")
    cred_b1 = sign_google_token(n3, sub="sub-once", email="once@example.test")
    assert b1.post("/login", {"nonce": n3, "credential": cred_b1}).status_code == 303
    b1.post("/logout")
    assert b1.post("/login", {"nonce": n3, "credential": cred_b1}).status_code == 400


def test_same_sub_new_email_same_person_and_same_email_new_sub_blocked(owner, app):
    # Same sub with new email stays the same person and refreshes email
    other = Browser(app)
    resp = other.login("meera", sub="sub-meera", email="meera.new@example.test")
    assert resp.status_code == 303
    assert owner.value("SELECT email FROM users WHERE google_sub='sub-meera'") == "meera.new@example.test"

    # Same email with a different sub is treated as a brand new identity (not the existing owner)
    stranger = Browser(app)
    resp = stranger.login("imp", sub="sub-different", email="meera.new@example.test")
    assert resp.status_code == 303
    assert resp.headers["Location"] == "/login/finish"
    assert stranger.value("SELECT COUNT(*) FROM families") == 1


def test_signup_redirects_and_keeps_code(make_app):
    app = make_app(OPEN_SIGNUP="0", SIGNUP_CODES="CARD-1:clinic")
    browser = Browser(app)
    resp = browser.get("/signup?code=CARD-1")
    assert resp.status_code == 303
    assert resp.headers["Location"] == "/login?code=CARD-1"


def test_closed_signup_code_and_admin_bypass(make_app):
    app = make_app(OPEN_SIGNUP="0", SIGNUP_CODES="CARD-1:clinic", ADMIN_EMAILS="boss@example.test")
    # Without code, normal user is refused
    b = Browser(app)
    creds = b.google_creds("/login", login="alice", email="alice@example.test")
    assert b.post("/login", creds).status_code == 303
    bad = b.post("/login/finish", {"family_name": "A", "display_name": "Alice", "consent": "1", "code": ""})
    assert bad.status_code == 400 and "code" in text(bad).lower()
    # With valid code, succeeds
    ok = b.post("/login/finish", {"family_name": "A", "display_name": "Alice", "consent": "1", "code": "CARD-1"})
    assert ok.status_code == 303
    assert b.value("SELECT channel FROM families") == "clinic"

    # Admin email needs no code
    admin_b = Browser(app).signup(login="boss", family="AdminFam", email="boss@example.test")
    assert admin_b.value("SELECT COUNT(*) FROM families") == 2


def test_two_first_signins_at_once_give_one_family(app):
    barrier = threading.Barrier(2)
    results = []
    lock = threading.Lock()

    def create():
        with app.app_context():
            barrier.wait(5)
            created = db.create_family(
                {"name": "RaceFam", "channel": "none", "created_at": 1000},
                {"google_sub": "sub-race", "display_name": "Race", "email": "race@example.test",
                 "role": "owner", "consent_version": auth.CONSENT_VERSION,
                 "consented_at": 1000, "created_at": 1000},
            )
            with lock:
                results.append(created)

    t1 = threading.Thread(target=create)
    t2 = threading.Thread(target=create)
    t1.start()
    t2.start()
    t1.join(10)
    t2.join(10)

    assert sum(1 for r in results if r is not None) == 1
    assert sum(1 for r in results if r is None) == 1


def test_invite_used_twice_expired_and_already_in_family(owner, app, now):
    token = owner.invite()
    # Used once succeeds, second gets 410
    assert Browser(app).join(token, "rohan").status_code == 303
    second = Browser(app)
    assert second.get(f"/join/{token}").status_code == 410
    assert second.join(token, "asha").status_code == 410

    # Expired invite gets 410
    exp_token = owner.invite()
    now.advance(days=7, seconds=1)
    assert Browser(app).get(f"/join/{exp_token}").status_code == 410

    # Someone already in a family gets refused and nothing changes
    fresh_token = owner.invite()
    other_owner = Browser(app).signup("other", "OtherFam")
    other_browser = Browser(app)
    res = other_browser.join(fresh_token, login="other", sub="sub-other", email="other@example.test")
    assert res.status_code == 409
    assert "already in a family" in text(res).lower()
    assert other_owner.value("SELECT COUNT(*) FROM users WHERE google_sub='sub-other'") == 1


def test_google_headers_only_on_google_pages(owner, anon):
    # Login page widens CSP and uses strict-origin-when-cross-origin
    login_resp = anon.get("/login")
    csp = login_resp.headers["Content-Security-Policy"]
    assert "https://accounts.google.com/gsi/client" in csp
    assert "https://accounts.google.com/gsi/style" in csp
    assert "frame-src https://accounts.google.com/gsi/" in csp
    assert "connect-src 'self' https://accounts.google.com/gsi/" in csp
    assert "unsafe-inline" not in csp
    assert login_resp.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"

    # Non-Google pages keep strict headers
    for resp in (anon.get("/welcome"), owner.get("/"), owner.get("/family")):
        strict = resp.headers["Content-Security-Policy"]
        assert "accounts.google.com" not in strict
        assert "unsafe-inline" not in strict
        assert resp.headers["Referrer-Policy"] == "same-origin"


def test_nothing_from_token_is_logged(app, caplog):
    browser = Browser(app)
    n = browser.nonce("/login")
    cred = sign_google_token(n, sub="sub-secret-999", email="secret-email@example.test", name="Secret Person")
    with caplog.at_level(logging.INFO, "smriticare"):
        resp = browser.post("/login", {"nonce": n, "credential": cred})
        assert resp.status_code == 303
    for secret in (cred, "sub-secret-999", "secret-email@example.test", "Secret Person", n):
        assert secret not in caplog.text


def test_next_stays_safe(owner, app):
    for target, expected in [
        ("/people", "/people"),
        ("https://evil.example/", "/"),
        ("//evil.example", "/"),
        ("/\\evil.example", "/"),
        ("/a\nb", "/"),
    ]:
        browser = Browser(app)
        resp = browser.login("meera", next_url=target)
        assert resp.headers["Location"] == expected, target


def test_signup_code_wrong_tries_throttled(make_app):
    app = make_app(OPEN_SIGNUP="0", SIGNUP_CODES="CARD-1:clinic")
    b = Browser(app)
    creds = b.google_creds("/login", login="guesser", email="guesser@example.test")
    assert b.post("/login", creds).status_code == 303

    # First 5 wrong tries get 400; the 6th hits per-pending limit (429).
    for _ in range(5):
        resp = b.post("/login/finish", {"family_name": "G", "display_name": "G", "consent": "1", "code": "WRONG"})
        assert resp.status_code == 400
    assert b.post("/login/finish", {"family_name": "G", "display_name": "G", "consent": "1", "code": "WRONG"}).status_code == 429

    # A second pending sign-in from the same IP hits the per-IP limit (10) -> 429.
    b2 = Browser(app)
    creds2 = b2.google_creds("/login", login="guesser2", email="guesser2@example.test")
    assert b2.post("/login", creds2).status_code == 303
    for _ in range(5):
        resp = b2.post("/login/finish", {"family_name": "G2", "display_name": "G2", "consent": "1", "code": "WRONG"})
        assert resp.status_code == 400
    b3 = Browser(app)
    creds3 = b3.google_creds("/login", login="guesser3", email="guesser3@example.test")
    assert b3.post("/login", creds3).status_code == 303
    assert b3.post("/login/finish", {"family_name": "G3", "display_name": "G3", "consent": "1", "code": "WRONG"}).status_code == 429


def test_invite_guessing_throttled(app):
    b = Browser(app)
    for i in range(10):
        assert b.get(f"/join/bad-token-{i}").status_code == 410
    assert b.get("/join/bad-token-10").status_code == 429


def test_blocking_follows_google_sub_as_well_as_email(owner, app):
    with app.app_context():
        auth.set_blocked("meera@example.test", True)

    # Existing session is now dead even though DB user email isn't checked alone.
    resp = owner.get("/family")
    assert resp.status_code == 303 and "/login" in resp.headers["Location"]

    # Signing in with the same Google sub and a DIFFERENT email is still blocked.
    other = Browser(app)
    blocked_login = other.login("meera", sub="sub-meera", email="meera.renamed@example.test")
    assert blocked_login.status_code == 403
    assert "blocked" in text(blocked_login).lower()

    # Unblocking restores access.
    with app.app_context():
        auth.set_blocked("meera@example.test", False)
    assert Browser(app).login("meera", sub="sub-meera", email="meera.renamed@example.test").status_code == 303
