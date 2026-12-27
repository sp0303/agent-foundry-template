"""Tests for the super admin console, operator mode, audit log and family transfers."""
import pytest
from flask import Response

from smriticare import admin, auth, db
from conftest import Browser, text


ADMIN_EMAIL = "ops@example.com"


def _make_admin(monkeypatch, flag=True, email=ADMIN_EMAIL):
    monkeypatch.setattr(auth, "is_admin", lambda: flag)
    monkeypatch.setattr(
        auth,
        "who",
        lambda: {"email": email, "owner_id": 1, "person_id": 1, "admin": flag, "acting": False},
    )


def test_admin_returns_404_when_not_admin(app, monkeypatch):
    _make_admin(monkeypatch, flag=False)
    browser = Browser(app).signup(login="meera", family="Kulkarni")

    for path in (
        "/admin",
        "/admin/",
        "/admin/ai",
        "/admin/log",
        "/admin/owners/1",
        "/admin/owners/1/enter",
        "/admin/owners/1/block",
        "/admin/owners/1/unblock",
        "/admin/owners/1/members/1/move",
        "/admin/owners/1/members/1/make-owner",
    ):
        assert browser.get(path).status_code == 404, path

    for path in (
        "/admin/leave",
        "/admin/owners/1/enter",
        "/admin/owners/1/block",
        "/admin/owners/1/unblock",
        "/admin/owners/1/members/1/move",
        "/admin/owners/1/members/1/make-owner",
    ):
        assert browser.post(path).status_code == 404, path


def test_admin_index_lists_people_and_search(app, monkeypatch):
    owner1 = Browser(app).signup(login="meera", family="Kulkarni")
    token = owner1.invite()
    Browser(app).join(token, login="rohan")
    Browser(app).signup(login="anita", family="Desai")

    _make_admin(monkeypatch, flag=True)
    res = owner1.get("/admin")
    assert res.status_code == 200
    body = text(res)
    assert "Kulkarni" in body
    assert "Desai" in body
    assert "meera" in body
    assert "rohan" in body
    assert "anita" in body
    assert 'data-label="Email"' in body
    assert 'data-label="Family"' in body
    assert 'tabindex="0" role="region"' in body

    filtered = owner1.get("/admin?q=Desai")
    assert filtered.status_code == 200
    fbody = text(filtered)
    assert "Desai" in fbody
    assert "Kulkarni" not in fbody


def test_admin_owner_page_and_confirm_pages(app, monkeypatch):
    owner1 = Browser(app).signup(login="meera", family="Kulkarni")
    person = owner1.add_person("Savitri")
    owner1.add_medicine(person, "Metformin")
    owner1.add_question(person, "When to repeat?")
    token = owner1.invite()
    Browser(app).join(token, login="rohan")
    Browser(app).signup(login="anita", family="Desai")

    mdb = db.mongo(app.config)
    fid = mdb["families"].find_one({"tables.families.name": "Kulkarni"})["_id"]
    doc = mdb["families"].find_one({"_id": fid})
    rohan_id = next(u["id"] for u in doc["tables"]["users"] if u["google_sub"] == "sub-rohan")

    _make_admin(monkeypatch, flag=True)
    page = owner1.get(f"/admin/owners/{fid}")
    assert page.status_code == 200
    body = text(page)
    assert "Kulkarni" in body
    assert "Open as operator" in body
    assert "rohan" in body
    assert 'data-label="Email"' in body
    assert 'data-label="Actions"' in body
    assert 'tabindex="0" role="region"' in body

    # Every change has a confirmation page explaining what will happen.
    assert owner1.get(f"/admin/owners/{fid}/enter").status_code == 200
    assert owner1.get(f"/admin/owners/{fid}/block?email=rohan@example.test").status_code == 200
    assert owner1.get(f"/admin/owners/{fid}/unblock?email=rohan@example.test").status_code == 200
    assert owner1.get(f"/admin/owners/{fid}/members/{rohan_id}/move").status_code == 200
    assert owner1.get(f"/admin/owners/{fid}/members/{rohan_id}/make-owner").status_code == 200


def test_admin_ai_report_page(app, monkeypatch):
    owner = Browser(app).signup(login="meera", family="Kulkarni")
    _make_admin(monkeypatch, flag=True)

    sample_report = {
        "total": {
            "calls": 5,
            "tokens": 1200,
            "seconds": 120,
            "micro_usd": 250000,
            "unknown_cost": 1,
            "failures": 1,
        },
        "by_person": {"meera@example.com": {"calls": 5, "tokens": 1200, "seconds": 120, "micro_usd": 250000, "unknown_cost": 1, "failures": 1}},
        "by_model": {"gemini-3.1-flash-lite": {"calls": 4, "tokens": 1000, "seconds": 0, "micro_usd": 250000, "unknown_cost": 0, "failures": 1}},
        "by_kind": {"chat": {"calls": 5, "tokens": 1200, "seconds": 120, "micro_usd": 250000, "unknown_cost": 1, "failures": 1}},
        "by_day": {"2027-01-04": {"calls": 5, "tokens": 1200, "seconds": 120, "micro_usd": 250000, "unknown_cost": 1, "failures": 1}},
    }

    from smriticare.helper import usage

    monkeypatch.setattr(usage, "report", lambda first, last: sample_report)
    res = owner.get("/admin/ai?month=2027-01")
    assert res.status_code == 200
    body = text(res)
    assert "Price not known" in body
    assert "$0.2500" in body
    assert "Google's price page as shown by search, 27 Dec 2026" in body
    assert "2.0" in body  # 120 seconds = 2.0 voice minutes
    assert "live voice" in body.lower()
    assert "estimate" in body.lower()
    assert 'data-label="Person"' in body
    assert 'data-label="Model"' in body
    assert 'tabindex="0" role="region"' in body


def test_admin_enter_and_leave_call_auth(app, monkeypatch):
    owner = Browser(app).signup(login="meera", family="Kulkarni")
    fid = db.mongo(app.config)["families"].find_one({"tables.families.name": "Kulkarni"})["_id"]
    calls = []
    _make_admin(monkeypatch, flag=True)
    monkeypatch.setattr(auth, "act_as", lambda oid: calls.append(("enter", oid)))
    monkeypatch.setattr(auth, "stop_acting", lambda: calls.append(("leave", None)))

    r_enter = owner.post(f"/admin/owners/{fid}/enter")
    assert r_enter.status_code == 303
    assert ("enter", fid) in calls

    r_leave = owner.post("/admin/leave")
    assert r_leave.status_code == 303
    assert ("leave", None) in calls


def test_admin_block_and_unblock_call_auth_and_log(app, monkeypatch):
    owner = Browser(app).signup(login="meera", family="Kulkarni")
    fid = db.mongo(app.config)["families"].find_one({"tables.families.name": "Kulkarni"})["_id"]
    blocked_calls = []
    _make_admin(monkeypatch, flag=True)
    monkeypatch.setattr(auth, "set_blocked", lambda email, flag: blocked_calls.append((email, flag)))

    r1 = owner.post(f"/admin/owners/{fid}/block", {"email": "rohan@example.com"})
    assert r1.status_code == 303
    assert ("rohan@example.com", True) in blocked_calls

    r2 = owner.post(f"/admin/owners/{fid}/unblock", {"email": "rohan@example.com"})
    assert r2.status_code == 303
    assert ("rohan@example.com", False) in blocked_calls

    mdb = db.mongo(app.config)
    logs = list(mdb["admin_log"].find({"owner_id": fid}).sort("at", -1))
    assert len(logs) == 2


def test_diff_and_masking_in_before_after_change(app, monkeypatch):
    Browser(app).signup(login="meera", family="Kulkarni")
    mdb = db.mongo(app.config)
    fid = mdb["families"].find_one({"tables.families.name": "Kulkarni"})["_id"]

    monkeypatch.setattr(
        auth,
        "who",
        lambda: {"email": ADMIN_EMAIL, "owner_id": fid, "person_id": 1, "admin": True, "acting": True},
    )

    with app.test_request_context("/people/1/edit", method="POST"):
        admin.before_change()
        started = mdb["admin_log"].find_one({"owner_id": fid})
        assert started is not None
        assert started["state"] == "started"

        # Mutate family doc including a sensitive field check.
        with db.tx(fid) as conn:
            conn.execute("UPDATE families SET name='Kulkarni Updated' WHERE id=?", (fid,))

        admin.after_change(Response("ok", status=303))

    done = mdb["admin_log"].find_one({"owner_id": fid})
    assert done["state"] == "done"
    assert any(c["table"] == "families" for c in done["changes"])
    # Ensure sensitive fields including google_sub are masked in helper.
    masked = admin._mask_row({
        "id": 1,
        "google_sub": "sub-secret",
        "token_hash": "secret-tok",
        "csrf_token": "secret-csrf",
        "display_name": "Meera",
    })
    assert masked["google_sub"] == "[masked]"
    assert masked["token_hash"] == "[masked]"
    assert masked["csrf_token"] == "[masked]"
    assert masked["display_name"] == "Meera"


def test_before_change_propagates_log_write_failure(app, monkeypatch):
    Browser(app).signup(login="meera", family="Kulkarni")
    mdb = db.mongo(app.config)
    fid = mdb["families"].find_one({"tables.families.name": "Kulkarni"})["_id"]

    monkeypatch.setattr(
        auth,
        "who",
        lambda: {"email": ADMIN_EMAIL, "owner_id": fid, "person_id": 1, "admin": True, "acting": True},
    )

    orig_mongo = db.mongo

    class BrokenCol:
        def insert_one(self, _doc):
            raise RuntimeError("log unavailable")

    class BrokenDB:
        def __getitem__(self, name):
            if name == "admin_log":
                return BrokenCol()
            return orig_mongo(app.config)[name]

    monkeypatch.setattr(db, "mongo", lambda cfg=None: BrokenDB())

    with app.test_request_context("/people/1/edit", method="POST"):
        with pytest.raises(RuntimeError, match="log unavailable"):
            admin.before_change()


def test_move_member_is_safe_and_refuses_owner(app, monkeypatch):
    owner1 = Browser(app).signup(login="meera", family="Kulkarni")
    token = owner1.invite()
    Browser(app).join(token, login="rohan")
    Browser(app).signup(login="anita", family="Desai")

    mdb = db.mongo(app.config)
    f1 = mdb["families"].find_one({"tables.families.name": "Kulkarni"})["_id"]
    f2 = mdb["families"].find_one({"tables.families.name": "Desai"})["_id"]
    doc1 = mdb["families"].find_one({"_id": f1})
    meera_id = next(u["id"] for u in doc1["tables"]["users"] if u["google_sub"] == "sub-meera")
    rohan_id = next(u["id"] for u in doc1["tables"]["users"] if u["google_sub"] == "sub-rohan")

    _make_admin(monkeypatch, flag=True)

    # Cannot move the owner.
    res_owner = owner1.post(f"/admin/owners/{f1}/members/{meera_id}/move", {"target_family_id": str(f2)})
    assert res_owner.status_code == 303
    assert any(u["google_sub"] == "sub-meera" for u in mdb["families"].find_one({"_id": f1})["tables"]["users"])

    # Move member rohan from f1 to f2.
    res = owner1.post(f"/admin/owners/{f1}/members/{rohan_id}/move", {"target_family_id": str(f2)})
    assert res.status_code == 303
    assert not any(u["google_sub"] == "sub-rohan" for u in mdb["families"].find_one({"_id": f1})["tables"]["users"])
    assert any(u["google_sub"] == "sub-rohan" for u in mdb["families"].find_one({"_id": f2})["tables"]["users"])
    assert mdb["sessions"].count_documents({"family_id": f1, "user_id": rohan_id}) == 0

    # Raw google_sub must be masked in admin_log.
    log_entry = mdb["admin_log"].find_one({"owner_id": f1})
    assert log_entry is not None
    assert "sub-rohan" not in str(log_entry)
    assert log_entry["changes"][0]["before"]["google_sub"] == "[masked]"
    assert log_entry["changes"][0]["after"]["google_sub"] == "[masked]"

    # Re-running the move helper is safe / idempotent.
    with app.app_context():
        again = admin._move_member_account(mdb, f1, f2, rohan_id)
        assert again["already_moved"] is True


def test_make_owner_swaps_roles_and_ends_sessions(app, monkeypatch):
    owner1 = Browser(app).signup(login="meera", family="Kulkarni")
    token = owner1.invite()
    Browser(app).join(token, login="rohan")

    mdb = db.mongo(app.config)
    fid = mdb["families"].find_one({"tables.families.name": "Kulkarni"})["_id"]
    doc = mdb["families"].find_one({"_id": fid})
    meera_id = next(u["id"] for u in doc["tables"]["users"] if u["google_sub"] == "sub-meera")
    rohan_id = next(u["id"] for u in doc["tables"]["users"] if u["google_sub"] == "sub-rohan")

    _make_admin(monkeypatch, flag=True)
    res = owner1.post(f"/admin/owners/{fid}/members/{rohan_id}/make-owner")
    assert res.status_code == 303

    updated = mdb["families"].find_one({"_id": fid})["tables"]["users"]
    by_sub = {u["google_sub"]: u for u in updated}
    assert by_sub["sub-rohan"]["role"] == "owner"
    assert by_sub["sub-meera"]["role"] == "member"
    assert mdb["sessions"].count_documents({"family_id": fid, "user_id": {"$in": [meera_id, rohan_id]}}) == 0


def test_acting_operator_cannot_delete_family(make_app):
    app = make_app(ADMIN_EMAILS=ADMIN_EMAIL)
    target = Browser(app).signup(login="meera", family="Kulkarni")
    operator = Browser(app).signup(login="ops", family="OpsFam", email=ADMIN_EMAIL)
    mdb = db.mongo(app.config)
    fid = mdb["families"].find_one({"tables.families.name": "Kulkarni"})["_id"]

    assert operator.post(f"/admin/owners/{fid}/enter").status_code == 303
    assert operator.get("/family/delete").status_code == 403
    assert operator.post("/family/delete", {"family_name": "Kulkarni"}).status_code == 403
    assert mdb["families"].find_one({"_id": fid}) is not None


def test_acting_enter_leave_export_and_print_are_logged(make_app):
    from conftest import PDF

    app = make_app(ADMIN_EMAILS=ADMIN_EMAIL)
    target = Browser(app).signup(login="meera", family="Kulkarni")
    person = target.add_person("Savitri")
    visit = target.add_visit(person, "2027-01-05", doctor="Dr Menon")
    target.upload(person, PDF, title="Blood test", date="2027-01-02")
    report = target.newest("reports")

    operator = Browser(app).signup(login="ops", family="OpsFam", email=ADMIN_EMAIL)
    mdb = db.mongo(app.config)
    fid = mdb["families"].find_one({"tables.families.name": "Kulkarni"})["_id"]

    assert operator.post(f"/admin/owners/{fid}/enter").status_code == 303
    assert operator.get(f"/visits/{visit}/brief").status_code == 200
    assert operator.get("/family/export").status_code == 200
    assert operator.get(f"/reports/{report}/file").status_code == 200
    assert operator.post("/admin/leave").status_code == 303

    routes = [doc["route"] for doc in mdb["admin_log"].find({"owner_id": fid})]
    assert "/admin/owners/<int:owner_id>/enter" in routes
    assert "/visits/<int:visit_id>/brief" in routes
    assert "/family/export" in routes
    assert "/reports/<int:report_id>/file" in routes
    assert "/admin/leave" in routes


def test_delete_family_strips_before_and_after_from_admin_log(app):
    owner = Browser(app).signup(login="meera", family="Kulkarni")
    mdb = db.mongo(app.config)
    fid = mdb["families"].find_one({"tables.families.name": "Kulkarni"})["_id"]

    mdb["admin_log"].insert_one({
        "at": 1700000000,
        "email": ADMIN_EMAIL,
        "owner_id": fid,
        "route": "/people/<int:person_id>/edit",
        "state": "done",
        "changes": [
            {
                "table": "persons",
                "id": "1000001",
                "before": {"name": "Secret Old Name"},
                "after": {"name": "Secret New Name"},
            }
        ],
    })

    owner.delete_family("Kulkarni", login="meera")
    entry = mdb["admin_log"].find_one({"owner_id": fid})
    assert entry is not None
    assert entry["at"] == 1700000000
    assert entry["email"] == ADMIN_EMAIL
    assert entry["route"] == "/people/<int:person_id>/edit"
    assert entry["changes"] == [{"table": "persons"}]
    assert "Secret Old Name" not in str(entry)
    assert "Secret New Name" not in str(entry)


def test_halfway_stopped_move_is_repeatable_via_route(app, monkeypatch):
    owner1 = Browser(app).signup(login="meera", family="Kulkarni")
    token = owner1.invite()
    Browser(app).join(token, login="rohan")
    Browser(app).signup(login="anita", family="Desai")

    mdb = db.mongo(app.config)
    f1 = mdb["families"].find_one({"tables.families.name": "Kulkarni"})["_id"]
    f2 = mdb["families"].find_one({"tables.families.name": "Desai"})["_id"]
    doc1 = mdb["families"].find_one({"_id": f1})
    rohan = next(u for u in doc1["tables"]["users"] if u["google_sub"] == "sub-rohan")
    rohan_id = rohan["id"]
    temp_sub = f"{admin.MOVING_PREFIX}{f1}_{rohan_id}_sub-rohan"

    # Simulate a move that stopped after removing from source, before restoring google_sub in target.
    with app.app_context():
        with db.tx(f2, database=mdb) as conn:
            conn.execute(
                "INSERT INTO users(family_id, google_sub, display_name, email, role, "
                "consent_version, consented_at, created_at) VALUES (?,?,?,?,?,?,?,?)",
                (f2, temp_sub, rohan["display_name"], rohan.get("email"), "member",
                 rohan["consent_version"], rohan["consented_at"], rohan["created_at"]),
            )
        with db.tx(f1, database=mdb) as conn:
            conn.execute("DELETE FROM users WHERE id=? AND family_id=?", (rohan_id, f1))

    _make_admin(monkeypatch, flag=True)
    res = owner1.post(f"/admin/owners/{f1}/members/{rohan_id}/move", {"target_family_id": str(f2)})
    assert res.status_code == 303

    target_users = mdb["families"].find_one({"_id": f2})["tables"]["users"]
    assert any(u["google_sub"] == "sub-rohan" for u in target_users)
    assert not any(u["google_sub"].startswith(admin.MOVING_PREFIX) for u in target_users)

    log_entry = mdb["admin_log"].find_one({"owner_id": f1})
    assert log_entry is not None
    assert log_entry["state"] == "done"
    assert log_entry["changes"][0]["table"] == "users"
