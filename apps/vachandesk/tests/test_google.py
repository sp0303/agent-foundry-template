"""Google Identity Services sign-in, nonce, codes, headers, blocking and admin acting."""
import io
import logging
import threading
import time

import pytest

from app import auth, db, google
from conftest import (
    _OTHER_PRIVATE_KEY,
    TEST_GOOGLE_CLIENT_ID,
    Owner,
    csrf_in,
    make_id_token,
    nonce_in,
    text_of,
)


def _get_login(web, path="/login"):
    html = web.get(path).get_data(as_text=True)
    return csrf_in(html), nonce_in(html)


def _post_login(web, csrf, nonce, credential, **extra):
    return web.post("/login", data={"csrf": csrf, "nonce": nonce, "credential": credential, **extra})


def _count(app, col):
    return db.mongo(app.config)[col].count_documents({})


@pytest.mark.parametrize("bad_kwargs", [
    {"aud": "other-client.apps.googleusercontent.com"},
    {"iss": "https://evil.example"},
    {"key": _OTHER_PRIVATE_KEY},
    {"alg": "none"},
    {"alg": "HS256"},
    {"exp": int(time.time()) - 120},
    {"email_verified": False},
    {"sub": ""},
    {"email": ""},
])
def test_bad_google_tokens_never_sign_in(app, bad_kwargs):
    web = app.test_client()
    csrf, nonce = _get_login(web)
    token = make_id_token(nonce=nonce, **bad_kwargs)
    response = _post_login(web, csrf, nonce, token)
    assert response.status_code == 400
    assert _count(app, "workspaces") == 0
    assert _count(app, "sessions") == 0


def test_missing_or_used_or_other_browser_nonce_refused(app):
    web1 = app.test_client()
    web2 = app.test_client()
    csrf1, nonce1 = _get_login(web1)
    csrf2, nonce2 = _get_login(web2)

    # Missing nonce in token
    tok_no_nonce = make_id_token(nonce=None)
    assert _post_login(web1, csrf1, nonce1, tok_no_nonce).status_code == 400
    assert _count(app, "workspaces") == 0

    # Another browser's nonce
    csrf1, nonce1 = _get_login(web1)
    tok_other = make_id_token(nonce=nonce2)
    assert _post_login(web1, csrf1, nonce1, tok_other).status_code == 400
    assert _post_login(web1, csrf1, nonce2, tok_other).status_code == 400
    assert _count(app, "workspaces") == 0

    # Used nonce (works strictly once)
    csrf1, nonce1 = _get_login(web1)
    tok_good = make_id_token(nonce=nonce1)
    assert _post_login(web1, csrf1, nonce1, tok_good).status_code == 303
    assert _count(app, "workspaces") == 1
    assert _post_login(web1, csrf1, nonce1, tok_good).status_code == 400


def test_same_sub_new_email_same_workspace_and_same_email_new_sub_separate(app):
    a = Owner(app, sub="sub-1", email="first@example.com", name="First", business="Studio A")
    wid_a = a.id

    # Same sub with a new email stays the same workspace and refreshes email + name.
    web = app.test_client()
    csrf, nonce = _get_login(web)
    tok = make_id_token(sub="sub-1", email="updated@example.com", name="Updated", nonce=nonce)
    response = _post_login(web, csrf, nonce, tok)
    assert response.status_code == 303
    assert response.location == "/"
    assert _count(app, "workspaces") == 1
    ws = a.one("SELECT * FROM workspaces WHERE id=?", wid_a)
    assert ws["email"] == "updated@example.com"
    assert ws["owner_name"] == "Updated"

    # Same email with a different sub does NOT get into workspace A.
    web2 = app.test_client()
    csrf2, nonce2 = _get_login(web2)
    tok2 = make_id_token(sub="sub-2", email="updated@example.com", name="Other", nonce=nonce2)
    response2 = _post_login(web2, csrf2, nonce2, tok2)
    assert response2.status_code == 303
    assert _count(app, "workspaces") == 2
    assert web2.get("/").location == "/setup"


def test_two_first_signins_at_once_make_one_workspace(app):
    results = []
    lock = threading.Lock()
    barrier = threading.Barrier(2)

    def sign_in_once(label):
        web = app.test_client()
        csrf, nonce = _get_login(web)
        tok = make_id_token(sub="sub-race", email="race@example.com", name=label, nonce=nonce)
        barrier.wait(5)
        resp = _post_login(web, csrf, nonce, tok)
        with lock:
            results.append(resp.status_code)

    threads = [threading.Thread(target=sign_in_once, args=(n,)) for n in ("One", "Two")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)

    assert results == [303, 303]
    assert _count(app, "workspaces") == 1


def test_signup_redirects_keeping_code(app):
    web = app.test_client()
    assert web.get("/signup").location == "/login"
    assert web.get("/signup?code=MEETUP").location == "/login?code=MEETUP"


def test_closed_signup_codes_and_admin_bypass(make_app):
    app = make_app(
        OPEN_SIGNUP="0",
        SIGNUP_CODES="GOODCODE:meetup",
        ADMIN_EMAILS="admin@example.com",
    )
    web = app.test_client()

    # No code for normal email -> 400
    csrf, nonce = _get_login(web)
    tok = make_id_token(sub="sub-new", email="new@example.com", nonce=nonce)
    resp = _post_login(web, csrf, nonce, tok)
    assert resp.status_code == 400
    assert _count(app, "workspaces") == 0

    # Valid code -> creates workspace with channel
    csrf, nonce = _get_login(web, "/login?code=GOODCODE")
    tok = make_id_token(sub="sub-new", email="new@example.com", nonce=nonce)
    resp = _post_login(web, csrf, nonce, tok, code="goodcode")
    assert resp.status_code == 303
    assert "meetup\t1\t" in app.test_cli_runner().invoke(args=["report"]).output

    # Known account never needs a code
    web2 = app.test_client()
    csrf2, nonce2 = _get_login(web2)
    tok2 = make_id_token(sub="sub-new", email="new@example.com", nonce=nonce2)
    assert _post_login(web2, csrf2, nonce2, tok2).status_code == 303

    # ADMIN_EMAILS never need a code
    web_admin = app.test_client()
    csrf_a, nonce_a = _get_login(web_admin)
    tok_a = make_id_token(sub="sub-admin", email="ADMIN@example.com", nonce=nonce_a)
    assert _post_login(web_admin, csrf_a, nonce_a, tok_a).status_code == 303


def test_headers_on_login_vs_other_pages(app, owner):
    login_resp = app.test_client().get("/login")
    csp = login_resp.headers["Content-Security-Policy"]
    assert "https://accounts.google.com/gsi/client" in csp
    assert "https://accounts.google.com/gsi/" in csp
    assert "https://accounts.google.com/gsi/style" in csp
    assert "unsafe-inline" not in csp
    assert login_resp.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"

    for resp in (owner.get("/"), owner.get("/settings"), app.test_client().get("/welcome"),
                 app.test_client().get("/privacy")):
        other_csp = resp.headers["Content-Security-Policy"]
        assert "accounts.google.com" not in other_csp
        assert "unsafe-inline" not in other_csp
        assert resp.headers["Referrer-Policy"] == "same-origin"

    # Delete page also widens CSP for fresh Google sign-in
    del_resp = owner.get("/settings/delete")
    assert "https://accounts.google.com/gsi/client" in del_resp.headers["Content-Security-Policy"]
    assert del_resp.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_google_unconfigured_state(make_app):
    app = make_app(GOOGLE_CLIENT_ID="")
    resp = app.test_client().get("/login")
    assert resp.status_code == 200
    assert "not set up" in text_of(resp)


def test_nothing_from_token_is_logged(app):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logging.getLogger("app.requests").addHandler(handler)
    try:
        web = app.test_client()
        csrf, nonce = _get_login(web)
        token = make_id_token(sub="SECRET-SUB", email="secret@example.com", name="Secret", nonce=nonce)
        _post_login(web, csrf, nonce, token)
        logged = stream.getvalue()
    finally:
        logging.getLogger("app.requests").removeHandler(handler)
    assert "SECRET-SUB" not in logged
    assert "secret@example.com" not in logged
    assert token not in logged


def test_google_verify_allows_bare_issuer(app):
    with app.app_context():
        tok = make_id_token(iss="accounts.google.com", nonce="n1", aud=TEST_GOOGLE_CLIENT_ID)
        profile = google.verify(tok, "n1")
        assert profile["sub"] == "sub-kite"
        assert profile["email"] == "kite@example.com"


def test_blocked_email_cannot_sign_in_or_keep_session(app, owner):
    with app.app_context():
        auth.set_blocked(owner.email, True)
    assert owner.get("/").status_code == 303
    web = app.test_client()
    csrf, nonce = _get_login(web)
    tok = make_id_token(sub=owner.sub, email=owner.email, nonce=nonce)
    assert _post_login(web, csrf, nonce, tok).status_code == 403
    with app.app_context():
        auth.set_blocked(owner.email, False)
    assert owner.get("/").status_code == 303  # session was ended on block
    csrf, nonce = _get_login(web)
    tok = make_id_token(sub=owner.sub, email=owner.email, nonce=nonce)
    assert _post_login(web, csrf, nonce, tok).status_code == 303


def test_delete_requires_fresh_google_for_same_owner(app, owner):
    # Wrong sub refused
    html = owner.get("/settings/delete").get_data(as_text=True)
    nonce = nonce_in(html)
    wrong_tok = make_id_token(sub="sub-other", email="other@example.com", nonce=nonce)
    assert owner.post("/settings/delete", {
        "business_name": owner.business, "nonce": nonce, "credential": wrong_tok,
    }).status_code == 400
    assert owner.id is not None

    # Correct sub deletes
    nonce, good_tok = owner.fresh_google()
    resp = owner.post("/settings/delete", {
        "business_name": owner.business, "nonce": nonce, "credential": good_tok,
    })
    assert resp.location == "/goodbye"
