"""Account security with Google sign-in: sessions, address limits, identity and deletion."""
from app import auth, db
from conftest import Owner, csrf_in, make_id_token, nonce_in


def browser(app, ip=None):
    web = app.test_client()
    if ip:
        web.environ_base["REMOTE_ADDR"] = ip
    return web


def google_login(app, sub="sub-kite", email=None, name="Owner", credential=None, web=None, ip=None):
    web = web or browser(app, ip)
    html = web.get("/login").get_data(as_text=True)
    csrf, nonce = csrf_in(html), nonce_in(html)
    if credential is None:
        credential = make_id_token(
            sub=sub,
            email=email or f"{sub}@example.com",
            name=name,
            nonce=nonce,
        )
    response = web.post("/login", data={"csrf": csrf, "nonce": nonce, "credential": credential})
    return web, response


def fill_login_limit(app, ip):
    for _ in range(60):
        _web, response = google_login(app, credential="bad", ip=ip)
        assert response.status_code == 400
    assert google_login(app, credential="bad", ip=ip)[1].status_code == 429


def test_sessions_ended_elsewhere_stop_working_immediately(app, owner):
    second, resp = google_login(app, sub=owner.sub, email=owner.email, name=owner.name)
    assert resp.status_code == 303
    assert owner.get("/settings").status_code == 200
    assert second.get("/settings").status_code == 200

    with app.app_context():
        auth.end_all(owner.id, database=db.mongo(app.config))

    assert owner.get("/settings").status_code == 303
    assert second.get("/settings").status_code == 303


def test_blocking_ends_every_session_and_refuses_new_sign_in(app, owner):
    assert owner.get("/settings").status_code == 200
    with app.app_context():
        auth.set_blocked(owner.email, True)
    assert owner.get("/settings").status_code == 303
    _web, refused = google_login(app, sub=owner.sub, email=owner.email, name=owner.name)
    assert refused.status_code == 403

    with app.app_context():
        auth.set_blocked(owner.email, False)
    web, ok = google_login(app, sub=owner.sub, email=owner.email, name=owner.name)
    assert ok.status_code == 303 and web.get("/settings").status_code == 200


def test_taken_identity_cannot_create_a_second_workspace(app, owner):
    assert db.create_workspace(
        {"google_sub": owner.sub, "email": "other@example.com", "owner_name": "Other", "created_at": 1},
        database=db.mongo(app.config),
    ) is None
    _web, response = google_login(app, sub=owner.sub, email=owner.email, name=owner.name)
    assert response.status_code == 303
    assert owner.one("SELECT COUNT(*) FROM workspaces") == 1
    assert db.by_sub(owner.sub, database=db.mongo(app.config))["id"] == owner.id


def test_delete_refuses_someone_elses_google_token(app, owner):
    other = Owner(app, login="other", business="Other Works")
    nonce, _own_cred = owner.fresh_google()
    theirs = make_id_token(sub=other.sub, email=other.email, name=other.name, nonce=nonce)
    response = owner.post("/settings/delete", {
        "business_name": owner.business,
        "nonce": nonce,
        "credential": theirs,
    })
    assert response.status_code == 400
    assert owner.one("SELECT COUNT(*) FROM workspaces WHERE id=?", owner.id) == 1
    assert owner.get("/settings").status_code == 200


def test_delete_refuses_a_reused_or_foreign_nonce_token(app, owner):
    nonce, cred = owner.fresh_google()
    # Wrong business name still burns the nonce so the same Google token cannot be replayed.
    first = owner.post("/settings/delete", {
        "business_name": "wrong name",
        "nonce": nonce,
        "credential": cred,
    })
    assert first.status_code == 400
    replayed = owner.post("/settings/delete", {
        "business_name": owner.business,
        "nonce": nonce,
        "credential": cred,
    })
    assert replayed.status_code == 400
    assert owner.one("SELECT COUNT(*) FROM workspaces WHERE id=?", owner.id) == 1

    # A nonce and token minted for another browser session cannot confirm this owner's delete.
    other = Owner(app, login="other", business="Other Works")
    foreign_nonce, _ = other.fresh_google()
    forged = make_id_token(sub=owner.sub, email=owner.email, name=owner.name, nonce=foreign_nonce)
    cross = owner.post("/settings/delete", {
        "business_name": owner.business,
        "nonce": foreign_nonce,
        "credential": forged,
    })
    assert cross.status_code == 400
    assert owner.one("SELECT COUNT(*) FROM workspaces WHERE id=?", owner.id) == 1


def test_signed_in_confirmations_ignore_failures_from_elsewhere(app, owner):
    fill_login_limit(app, ip="10.1.1.1")
    nonce, cred = owner.fresh_google()
    response = owner.post("/settings/delete", {
        "business_name": owner.business,
        "nonce": nonce,
        "credential": cred,
    })
    assert response.status_code == 303 and response.location == "/goodbye"


def test_ipv6_is_limited_by_its_64(app, owner):
    codes = [google_login(app, credential="bad", ip=f"2001:db8:0:1::{n:x}")[1].status_code
             for n in range(1, 62)]
    assert codes == [400] * 60 + [429]
    assert google_login(app, credential="bad", ip="2001:db8:0:2::1")[1].status_code == 400


def test_blocking_matches_google_sub_even_when_email_differs(app, owner):
    assert owner.get("/settings").status_code == 200
    mdb = db.mongo(app.config)
    mdb["blocked"].insert_one({"_id": "old-address@example.com", "sub": owner.sub, "at": 1})

    with app.app_context():
        assert auth._is_blocked("different@example.com", sub=owner.sub, database=mdb) is True
        assert auth._is_blocked("different@example.com", sub="sub-other", database=mdb) is False

    assert owner.get("/settings").status_code == 303
    _web, refused = google_login(app, sub=owner.sub, email="new-address@example.com", name=owner.name)
    assert refused.status_code == 403
