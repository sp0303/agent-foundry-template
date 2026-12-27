"""Tests for super admin screens, acting mode, audit log, AI costs and account links."""
import re
import types

import pytest
from flask import g

from app import admin, auth, clock, db
from app.text import admin_en, en
from conftest import Owner, csrf_in, text_of, visit


class FakeAdminState:
    """In-memory stand-in for Part L's frozen auth helpers when testing standalone."""

    def __init__(self, database, admin_emails=()):
        self.database = database
        self.admin_emails = frozenset(e.lower() for e in admin_emails)
        self.current_email = ""
        self.acting_owner = None
        self.blocked = set()

    def is_admin(self):
        return bool(self.current_email and self.current_email.lower() in self.admin_emails)

    def who(self):
        session = auth.read_session()
        wid = session["workspace_id"] if session else None
        acting = bool(self.acting_owner is not None and self.is_admin())
        return {
            "email": self.current_email,
            "owner_id": self.acting_owner if acting else wid,
            "person_id": wid,
            "admin": self.is_admin(),
            "acting": acting,
        }

    def act_as(self, owner_id):
        self.acting_owner = owner_id
        session = auth.read_session()
        if session:
            self.database["sessions"].update_one(
                {"_id": session["token_hash"]},
                {"$set": {"acting": owner_id}},
            )

    def stop_acting(self):
        self.acting_owner = None
        session = auth.read_session()
        if session:
            self.database["sessions"].update_one(
                {"_id": session["token_hash"]},
                {"$unset": {"acting": ""}},
            )

    def set_blocked(self, email, blocked, sub=None):
        email = email.lower()
        if blocked:
            self.blocked.add(email)
            doc = {"_id": email}
            if sub:
                doc["sub"] = sub.strip()
            self.database["blocked"].replace_one({"_id": email}, doc, upsert=True)
        else:
            self.blocked.discard(email)
            self.database["blocked"].delete_one({"_id": email})


@pytest.fixture
def admin_app(make_app, monkeypatch):
    app = make_app(ADMIN_EMAILS="ops@example.com")
    en.TEXT.update(admin_en.TEXT)
    if "admin" not in app.blueprints:
        app.register_blueprint(admin.bp)

    mdb = db.mongo(app.config)
    state = FakeAdminState(mdb, admin_emails=("ops@example.com",))

    monkeypatch.setattr(auth, "is_admin", state.is_admin, raising=False)
    monkeypatch.setattr(auth, "who", state.who, raising=False)
    monkeypatch.setattr(auth, "act_as", state.act_as, raising=False)
    monkeypatch.setattr(auth, "stop_acting", state.stop_acting, raising=False)
    monkeypatch.setattr(auth, "set_blocked", state.set_blocked, raising=False)

    app.admin_state = state
    return app


def _set_workspace_email(app, wid, email, name="Owner Name"):
    mdb = db.mongo(app.config)
    doc = mdb["workspaces"].find_one({"_id": wid})
    doc["tables"]["workspaces"][0]["email"] = email.lower()
    doc["tables"]["workspaces"][0]["owner_name"] = name
    mdb["workspaces"].replace_one({"_id": wid}, doc)


def _seed_ai_calls(app, wid, email="owner@example.com", month="2026-06"):
    mdb = db.mongo(app.config)
    mdb["ai_calls"].insert_many([
        {
            "at": clock.now(),
            "day": f"{month}-15",
            "month": month,
            "email": email,
            "owner_id": wid,
            "kind": "chat",
            "model": "gemini-3.1-flash-lite",
            "tokens_in": 1000,
            "tokens_out": 500,
            "seconds": 0,
            "micro_usd": 1000,
            "ok": True,
            "error": None,
            "ms": 200,
        },
        {
            "at": clock.now(),
            "day": f"{month}-16",
            "month": month,
            "email": email,
            "owner_id": wid,
            "kind": "speech",
            "model": "unknown-model",
            "tokens_in": 0,
            "tokens_out": 0,
            "seconds": 60,
            "micro_usd": None,
            "ok": False,
            "error": "busy",
            "ms": 400,
        },
    ])


def _install_fake_usage(monkeypatch):
    def fake_report(first_day, last_day):
        return {
            "total": {
                "calls": 2,
                "tokens": 1500,
                "seconds": 120,
                "micro_usd": 1_000_000,
                "unknown_cost": 1,
                "failures": 1,
            },
            "by_person": {
                "owner@example.com": {
                    "calls": 2, "tokens": 1500, "seconds": 120,
                    "micro_usd": 1_000_000, "unknown_cost": 1, "failures": 1,
                },
            },
            "by_model": {
                "gemini-3.1-flash-lite": {
                    "calls": 1, "tokens": 1500, "seconds": 0,
                    "micro_usd": 1_000_000, "unknown_cost": 0, "failures": 0,
                },
                "unknown-model": {
                    "calls": 1, "tokens": 0, "seconds": 120,
                    "micro_usd": 0, "unknown_cost": 1, "failures": 1,
                },
            },
            "by_day": {
                "2026-06-15": {
                    "calls": 2, "tokens": 1500, "seconds": 120,
                    "micro_usd": 1_000_000, "unknown_cost": 1, "failures": 1,
                },
            },
            "by_kind": {
                "chat": {
                    "calls": 1, "tokens": 1500, "seconds": 0,
                    "micro_usd": 1_000_000, "unknown_cost": 0, "failures": 0,
                },
                "speech": {
                    "calls": 1, "tokens": 0, "seconds": 120,
                    "micro_usd": 0, "unknown_cost": 1, "failures": 1,
                },
            },
        }

    mod = types.SimpleNamespace(
        PRICES={
            "gemini-3.1-flash-lite": {
                "text_in": 0.25,
                "audio_in": 0.50,
                "text_out": 1.50,
                "audio_out": 1.50,
                "source": "Google's price page as shown by search",
                "source_date": "27 Dec 2026",
                "notes": "Thinking tokens count as output.",
            },
            "gemini-3.8-flash-lite-tts": {
                "text_in": 0.0,
                "audio_in": 0.0,
                "text_out": 6.00,
                "audio_out": 6.00,
                "source": "Google's price page as shown by search",
                "source_date": "27 Dec 2026",
                "changes": [
                    {"from": "2027-01-01", "text_out": 12.00, "audio_out": 12.00},
                ],
                "unknown_notes": ["Speech text-in price unknown: counted as 0."],
            },
        },
        report=fake_report,
    )
    monkeypatch.setattr(admin, "_usage_module", lambda: mod)


def _assert_no_inline_code(html):
    assert "<script>" not in html.lower()
    assert not re.search(r'<script(?![^>]*\bsrc=)[^>]*>', html, re.I)
    assert not re.search(r'\sstyle\s*=', html, re.I)


def test_admin_text_rules():
    for key, value in admin_en.TEXT.items():
        assert key.startswith("admin."), key
        assert "!" not in value, (key, value)


def test_non_admin_gets_404_everywhere(admin_app):
    owner = Owner(admin_app)
    admin_app.admin_state.current_email = "regular@example.com"
    wid = owner.id

    get_paths = [
        "/admin/",
        f"/admin/owners/{wid}",
        "/admin/ai",
        "/admin/log",
        f"/admin/owners/{wid}/enter",
        f"/admin/owners/{wid}/block",
        f"/admin/owners/{wid}/unblock",
        f"/admin/owners/{wid}/move-project",
        f"/admin/owners/{wid}/transfer",
    ]
    for path in get_paths:
        assert owner.get(path).status_code == 404, path

    post_paths = [
        f"/admin/owners/{wid}/enter",
        "/admin/leave",
        f"/admin/owners/{wid}/block",
        f"/admin/owners/{wid}/unblock",
        f"/admin/owners/{wid}/move-project",
        f"/admin/owners/{wid}/transfer",
    ]
    for path in post_paths:
        assert owner.post(path, {}).status_code == 404, path


def test_admin_index_and_search(admin_app):
    o1 = Owner(admin_app, login="alpha", business="Alpha Studio")
    o2 = Owner(admin_app, login="beta", business="Beta Design")
    _set_workspace_email(admin_app, o1.id, "alpha@example.com", "Alice")
    _set_workspace_email(admin_app, o2.id, "beta@example.com", "Bob")
    _seed_ai_calls(admin_app, o1.id, "alpha@example.com", month="2026-06")
    admin_app.admin_state.current_email = "ops@example.com"

    resp = o1.get("/admin/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    _assert_no_inline_code(html)
    txt = text_of(html)
    assert "Alpha Studio" in txt
    assert "Beta Design" in txt
    assert "alpha@example.com" in txt
    assert "Owners" in txt
    assert "Members" in txt

    filtered = o1.get("/admin/?q=beta")
    assert filtered.status_code == 200
    ftxt = text_of(filtered)
    assert "Beta Design" in ftxt
    assert "Alpha Studio" not in ftxt


def test_admin_owner_page_and_block_unblock(admin_app):
    ops = Owner(admin_app, login="ops", business="Ops", email="ops@example.com")
    owner = Owner(admin_app, login="kite", business="Kite Studio")
    _set_workspace_email(admin_app, owner.id, "kite@example.com", "Kite Owner")
    owner.project("Site", "50000")
    _seed_ai_calls(admin_app, owner.id, "kite@example.com", month="2026-06")
    admin_app.admin_state.current_email = "ops@example.com"

    resp = ops.get(f"/admin/owners/{owner.id}")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    _assert_no_inline_code(html)
    txt = text_of(html)
    assert "Kite Studio" in txt
    assert "kite@example.com" in txt
    assert "Open as operator" in txt
    assert "Block" in txt

    assert ops.get("/admin/owners/999999").status_code == 404

    # Block confirmation page
    confirm = ops.get(f"/admin/owners/{owner.id}/block")
    assert confirm.status_code == 200
    assert "kite@example.com" in text_of(confirm)

    # Confirm block posts, adds email + Google sub to blocked collection, and ends owner sessions
    post = ops.post(f"/admin/owners/{owner.id}/block", {})
    assert post.status_code == 303
    mdb = db.mongo(admin_app.config)
    blocked_doc = mdb["blocked"].find_one({"_id": "kite@example.com"})
    assert blocked_doc is not None
    assert blocked_doc["sub"] == owner.sub
    assert mdb["sessions"].count_documents({"workspace_id": owner.id}) == 0
    block_log = mdb["admin_log"].find_one({"owner_id": owner.id, "endpoint": "admin.block"})
    assert block_log is not None
    assert owner.sub not in str(block_log["changes"])

    # Unblock removes both email and sub
    unblock = ops.post(f"/admin/owners/{owner.id}/unblock", {})
    assert unblock.status_code == 303
    assert mdb["blocked"].find_one({"_id": "kite@example.com"}) is None
    assert mdb["blocked"].find_one({"sub": owner.sub}) is None


def test_admin_enter_and_leave(admin_app):
    owner = Owner(admin_app, login="kite", business="Kite Studio")
    admin_app.admin_state.current_email = "ops@example.com"
    mdb = db.mongo(admin_app.config)

    confirm = owner.get(f"/admin/owners/{owner.id}/enter")
    assert confirm.status_code == 200
    assert "Kite Studio" in text_of(confirm)

    enter_resp = owner.post(f"/admin/owners/{owner.id}/enter", {})
    assert enter_resp.status_code == 303
    assert enter_resp.location.endswith("/")
    assert admin_app.admin_state.acting_owner == owner.id

    enter_log = mdb["admin_log"].find_one({"owner_id": owner.id, "endpoint": "admin.enter"})
    assert enter_log is not None
    assert enter_log["email"] == "ops@example.com"
    assert enter_log["route"] == f"/admin/owners/{owner.id}/enter"
    assert enter_log["status"] == "done"

    leave_resp = owner.post("/admin/leave", {})
    assert leave_resp.status_code == 303
    assert "/admin" in leave_resp.location
    assert admin_app.admin_state.acting_owner is None

    leave_log = mdb["admin_log"].find_one({"owner_id": owner.id, "endpoint": "admin.leave"})
    assert leave_log is not None
    assert leave_log["email"] == "ops@example.com"
    assert leave_log["route"] == "/admin/leave"
    assert leave_log["status"] == "done"


def test_admin_ai_page(admin_app, monkeypatch):
    owner = Owner(admin_app)
    admin_app.admin_state.current_email = "ops@example.com"
    _install_fake_usage(monkeypatch)

    resp = owner.get("/admin/ai?month=2026-06")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    _assert_no_inline_code(html)
    txt = text_of(html)
    assert "2026-06" in txt
    assert "$1.00" in txt
    assert "₹84.00" in txt
    assert "2.0 min" in txt
    assert "owner@example.com" in txt
    assert "gemini-3.1-flash-lite" in txt
    assert "unknown-model" in txt
    assert "27 Dec 2026" in txt
    assert "2027-01-01" in txt
    assert "$12.00" in txt
    assert "Speech text-in price unknown: counted as 0." in txt
    assert "Live voice costs are estimates." in txt


def test_before_and_after_change_logs_and_masks(admin_app):
    owner = Owner(admin_app, login="kite", business="Kite Studio")
    owner_id = owner.id
    admin_app.admin_state.current_email = "ops@example.com"
    mdb = db.mongo(admin_app.config)

    with admin_app.test_request_context("/clients/new", method="POST"):
        g.acting = True
        g.store = types.SimpleNamespace(workspace_id=owner_id)
        admin.before_change()
        started = mdb["admin_log"].find_one({"owner_id": owner_id})
        assert started is not None
        assert started["status"] == "started"

        with db.tx(owner_id, database=mdb) as conn:
            conn.execute(
                "INSERT INTO clients(workspace_id, name, contact, phone, email, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (owner_id, "New Client", "Sam", "9800000001", "", clock.now()),
            )
            conn.execute(
                "UPDATE workspaces SET google_sub=? WHERE id=?",
                ("secret-google-sub-value", owner_id),
            )

        resp = types.SimpleNamespace(status_code=303)
        admin.after_change(resp)

    entry = mdb["admin_log"].find_one({"owner_id": owner_id})
    assert entry is not None
    assert entry["status"] == "done"
    assert entry["email"] == "ops@example.com"
    assert entry["route"] == "/clients/new"
    tables = {ch["table"] for ch in entry["changes"]}
    assert "clients" in tables
    assert "workspaces" in tables
    # Sensitive google_sub is masked in the log.
    serialized = str(entry["changes"])
    assert "secret-google-sub-value" not in serialized
    assert "[masked]" in serialized

    # admin.log displays it
    log_resp = owner.get(f"/admin/log?owner={owner_id}")
    assert log_resp.status_code == 200
    assert "/clients/new" in text_of(log_resp)


def test_failed_log_write_stops_before_change(admin_app, monkeypatch):
    owner = Owner(admin_app)
    admin_app.admin_state.current_email = "ops@example.com"

    def broken_start(*_args, **_kwargs):
        raise RuntimeError("log unavailable")

    monkeypatch.setattr(admin, "_log_start", broken_start)
    with admin_app.test_request_context("/clients/new", method="POST"):
        g.acting = True
        g.store = types.SimpleNamespace(workspace_id=owner.id)
        with pytest.raises(RuntimeError, match="log unavailable"):
            admin.before_change()


def test_no_change_removes_started_log(admin_app):
    owner = Owner(admin_app)
    admin_app.admin_state.current_email = "ops@example.com"
    mdb = db.mongo(admin_app.config)

    with admin_app.test_request_context("/clients/new", method="POST"):
        g.acting = True
        g.store = types.SimpleNamespace(workspace_id=owner.id)
        admin.before_change()
        admin.after_change(types.SimpleNamespace(status_code=400))

    assert mdb["admin_log"].count_documents({"owner_id": owner.id}) == 0


def test_move_project_to_another_client(admin_app):
    owner = Owner(admin_app, login="kite", business="Kite Studio")
    other = Owner(admin_app, login="other", business="Other Studio")
    c1 = owner.client("Client One", "A")
    c2 = owner.client("Client Two", "B")
    c_other = other.client("Foreign Client", "X")
    pid = owner.project("Website", "50000", client_id=c1)
    admin_app.admin_state.current_email = "ops@example.com"

    # Foreign client refused
    bad = owner.post(
        f"/admin/owners/{owner.id}/move-project",
        {"project_id": str(pid), "client_id": str(c_other), "confirm": "yes"},
    )
    assert bad.status_code == 400

    # Without confirm renders confirmation page
    confirm = owner.post(
        f"/admin/owners/{owner.id}/move-project",
        {"project_id": str(pid), "client_id": str(c2)},
    )
    assert confirm.status_code == 200
    assert "Client One" in text_of(confirm)
    assert "Client Two" in text_of(confirm)
    assert owner.one("SELECT client_id FROM projects WHERE id=?", pid) == c1

    # Confirmed moves project
    ok = owner.post(
        f"/admin/owners/{owner.id}/move-project",
        {"project_id": str(pid), "client_id": str(c2), "confirm": "yes"},
    )
    assert ok.status_code == 303
    assert owner.one("SELECT client_id FROM projects WHERE id=?", pid) == c2

    # Running again is safe (idempotent)
    again = owner.post(
        f"/admin/owners/{owner.id}/move-project",
        {"project_id": str(pid), "client_id": str(c2), "confirm": "yes"},
    )
    assert again.status_code == 303
    assert owner.one("SELECT client_id FROM projects WHERE id=?", pid) == c2


def test_transfer_workspace_to_another_google_account(admin_app):
    ops = Owner(admin_app, login="ops", business="Ops", email="ops@example.com")
    src = Owner(admin_app, login="srcsub", business="Src Studio")
    src_id = src.id
    src.client("Client One", "A")
    dst_empty = Owner(admin_app, login="dstsub", business="Dst Studio")
    dst_id = dst_empty.id
    dst_sub = dst_empty.sub
    busy = Owner(admin_app, login="busysub", business="Busy Studio")
    busy.client("Busy Client", "B")

    _set_workspace_email(admin_app, src_id, "src@example.com", "Source Person")
    _set_workspace_email(admin_app, dst_id, "dst@example.com", "Target Person")
    _set_workspace_email(admin_app, busy.id, "busy@example.com", "Busy Person")
    admin_app.admin_state.current_email = "ops@example.com"

    # Missing email refused
    missing = ops.post(
        f"/admin/owners/{src_id}/transfer",
        {"email": "nobody@example.com", "confirm": "yes"},
    )
    assert missing.status_code == 400

    # Non-empty target workspace refused
    refused = ops.post(
        f"/admin/owners/{src_id}/transfer",
        {"email": "busy@example.com", "confirm": "yes"},
    )
    assert refused.status_code == 409

    # Without confirm renders confirmation page
    confirm = ops.post(
        f"/admin/owners/{src_id}/transfer",
        {"email": "dst@example.com"},
    )
    assert confirm.status_code == 200
    assert "dst@example.com" in text_of(confirm)

    # Confirm transfers ownership and ends sessions
    ok = ops.post(
        f"/admin/owners/{src_id}/transfer",
        {"email": "dst@example.com", "confirm": "yes"},
    )
    assert ok.status_code == 303

    mdb = db.mongo(admin_app.config)
    updated_src = mdb["workspaces"].find_one({"_id": src_id})
    ws_row = updated_src["tables"]["workspaces"][0]
    assert ws_row["email"] == "dst@example.com"
    assert ws_row["google_sub"] == dst_sub
    assert mdb["workspaces"].find_one({"_id": dst_id}) is None
    assert mdb["sessions"].count_documents({"workspace_id": src_id}) == 0
    assert mdb["sessions"].count_documents({"workspace_id": dst_id}) == 0


def test_client_answers_are_refused_for_a_real_operator(make_app):
    """The operator's own browser can never answer for a client, acting or not."""
    app = make_app(ADMIN_EMAILS="ops@example.com")
    owner = Owner(app, login="kite", business="Kite Studio", email="kite@example.com")
    item_id = owner.extra(owner.project("Site", "50000"), "Extra page", "4000")
    visitor = visit(owner, item_id)
    shown = visitor.shown()
    ops = Owner(app, login="ops", business="Ops", email="ops@example.com")
    client_web = visitor.web
    for acting in (False, True):
        if acting:
            assert ops.post(f"/admin/owners/{owner.id}/enter", {}).status_code == 303
        visitor.web = ops.web
        assert visitor.approve("Forged", shown=shown).status_code == 403
        assert visitor.decline("No").status_code == 403
        assert owner.one("SELECT COUNT(*) FROM approvals") == 0
    # The client, in a browser of their own, still can.
    visitor.web = client_web
    assert visitor.approve("Neha", shown=shown).status_code == 303
    assert owner.one("SELECT COUNT(*) FROM approvals") == 1


def test_real_admin_enter_edit_client_logs_and_keeps_owner_session(make_app):
    """End-to-end: real admin enters workspace, edits client, log shows diff, owner session intact."""
    app = make_app(ADMIN_EMAILS="ops@example.com")
    mdb = db.mongo(app.config)

    owner = Owner(app, login="kite", business="Kite Studio", email="kite@example.com")
    owner_id = owner.id
    cid = owner.client("Old Name", "Neha", "98111 11111", "neha@example.com")
    owner_session_before = mdb["sessions"].find_one({"email": "kite@example.com"})
    assert owner_session_before is not None

    ops = Owner(app, login="ops", business="Ops", email="ops@example.com")

    enter_resp = ops.post(f"/admin/owners/{owner_id}/enter", {})
    assert enter_resp.status_code == 303
    assert enter_resp.location.endswith("/")

    edit_resp = ops.post(f"/clients/{cid}/edit", {
        "name": "New Name",
        "contact": "Neha Updated",
        "phone": "98111 11111",
        "email": "neha@example.com",
    })
    assert edit_resp.status_code == 303

    assert owner.one("SELECT name FROM clients WHERE id=?", cid) == "New Name"
    assert owner.one("SELECT contact FROM clients WHERE id=?", cid) == "Neha Updated"

    entries = list(mdb["admin_log"].find({"owner_id": owner_id}))
    endpoints = {e["endpoint"] for e in entries}
    assert "admin.enter" in endpoints
    edit_entries = [e for e in entries if e["endpoint"] == "clients.edit"]
    assert len(edit_entries) == 1
    entry = edit_entries[0]
    assert entry["status"] == "done"
    assert entry["email"] == "ops@example.com"
    assert entry["route"] == f"/clients/{cid}/edit"
    assert entry["http_status"] == 303

    client_changes = [
        ch for ch in entry["changes"]
        if ch["table"] == "clients" and ch["id"] == cid
    ]
    assert len(client_changes) == 1
    assert client_changes[0]["before"]["name"] == "Old Name"
    assert client_changes[0]["after"]["name"] == "New Name"
    assert client_changes[0]["before"]["contact"] == "Neha"
    assert client_changes[0]["after"]["contact"] == "Neha Updated"

    log_resp = ops.get(f"/admin/log?owner={owner_id}")
    assert log_resp.status_code == 200
    log_txt = text_of(log_resp)
    assert f"/clients/{cid}/edit" in log_txt
    assert "Old Name" in log_txt
    assert "New Name" in log_txt

    owner_session_after = mdb["sessions"].find_one({"_id": owner_session_before["_id"]})
    assert owner_session_after == owner_session_before

    leave_resp = ops.post("/admin/leave", {})
    assert leave_resp.status_code == 303
    assert "/admin" in leave_resp.location
    assert mdb["sessions"].find_one({"_id": owner_session_before["_id"]}) == owner_session_before
    leave_entry = mdb["admin_log"].find_one({"owner_id": owner_id, "endpoint": "admin.leave"})
    assert leave_entry is not None
    assert leave_entry["email"] == "ops@example.com"
    assert leave_entry["route"] == "/admin/leave"


def test_acting_export_and_print_pages_logged(make_app):
    """Opening CSV export, ZIP export or statement print page while acting is always logged."""
    app = make_app(ADMIN_EMAILS="ops@example.com")
    mdb = db.mongo(app.config)

    owner = Owner(app, login="kite", business="Kite Studio", email="kite@example.com")
    owner_id = owner.id
    pid = owner.project("Site", "50000")

    # Normal owner opening export does not write to admin_log
    assert owner.get("/unbilled.csv").status_code == 200
    assert mdb["admin_log"].count_documents({}) == 0

    ops = Owner(app, login="ops", business="Ops", email="ops@example.com")
    assert ops.post(f"/admin/owners/{owner_id}/enter", {}).status_code == 303

    assert ops.get("/unbilled.csv").status_code == 200
    assert ops.get("/settings/export").status_code == 200
    assert ops.get(f"/projects/{pid}/statement").status_code == 200

    for endpoint, route in (
        ("home.unbilled_list", "/unbilled.csv"),
        ("settings.download", "/settings/export"),
        ("projects.statement", f"/projects/{pid}/statement"),
    ):
        entry = mdb["admin_log"].find_one({"owner_id": owner_id, "endpoint": endpoint})
        assert entry is not None, endpoint
        assert entry["email"] == "ops@example.com"
        assert entry["route"] == route
        assert entry["status"] == "done"
        assert entry["http_status"] == 200

    assert ops.post("/admin/leave", {}).status_code == 303


def test_delete_workspace_strips_admin_log_contents(make_app):
    """Deleting a workspace strips before/after row contents but keeps time, operator, route, table."""
    app = make_app(ADMIN_EMAILS="ops@example.com")
    mdb = db.mongo(app.config)

    owner = Owner(app, login="kite", business="Kite Studio", email="kite@example.com")
    owner_id = owner.id
    cid = owner.client("Secret Old Client", "Neha", "98111 11111", "neha@example.com")
    ops = Owner(app, login="ops", business="Ops", email="ops@example.com")

    assert ops.post(f"/admin/owners/{owner_id}/enter", {}).status_code == 303
    assert ops.post(f"/clients/{cid}/edit", {
        "name": "Secret New Client",
        "contact": "Neha Updated",
        "phone": "98111 11111",
        "email": "neha@example.com",
    }).status_code == 303
    assert ops.post("/admin/leave", {}).status_code == 303

    before_entry = mdb["admin_log"].find_one({"owner_id": owner_id, "endpoint": "clients.edit"})
    assert before_entry is not None
    expected_at = before_entry["at"]

    nonce, cred = owner.fresh_google("/settings/delete")
    del_resp = owner.post("/settings/delete", {
        "business_name": "Kite Studio",
        "nonce": nonce,
        "credential": cred,
    })
    assert del_resp.status_code == 303

    after_entry = mdb["admin_log"].find_one({"owner_id": owner_id, "endpoint": "clients.edit"})
    assert after_entry is not None
    assert after_entry["at"] == expected_at
    assert after_entry["email"] == "ops@example.com"
    assert after_entry["route"] == f"/clients/{cid}/edit"
    assert after_entry["scrubbed"] is True
    assert after_entry["changes"] == [{"table": "clients"}]
    serialized = str(after_entry)
    assert "Secret Old Client" not in serialized
    assert "Secret New Client" not in serialized
    assert "neha@example.com" not in serialized

    log_resp = ops.get(f"/admin/log?owner={owner_id}")
    assert log_resp.status_code == 200
    log_txt = text_of(log_resp)
    assert "clients" in log_txt
    assert "Details removed when workspace was deleted" in log_txt
    assert "Secret Old Client" not in log_txt
    assert "Secret New Client" not in log_txt


def test_block_stores_and_unblock_removes_sub_real_auth(make_app):
    """Real auth: blocking stores Google sub next to email; is_blocked reads sub; unblock removes both."""
    app = make_app(ADMIN_EMAILS="ops@example.com")
    mdb = db.mongo(app.config)

    owner = Owner(app, login="kite", business="Kite Studio", email="kite@example.com")
    owner_id = owner.id
    owner_sub = owner.sub
    ops = Owner(app, login="ops", business="Ops", email="ops@example.com")

    assert ops.post(f"/admin/owners/{owner_id}/block", {}).status_code == 303
    doc = mdb["blocked"].find_one({"_id": "kite@example.com"})
    assert doc is not None
    assert doc["sub"] == owner_sub
    with app.app_context():
        assert auth._is_blocked("", sub=owner_sub, database=mdb) is True
        assert auth._is_blocked("kite@example.com", database=mdb) is True

    assert ops.post(f"/admin/owners/{owner_id}/unblock", {}).status_code == 303
    assert mdb["blocked"].find_one({"_id": "kite@example.com"}) is None
    assert mdb["blocked"].find_one({"sub": owner_sub}) is None
    with app.app_context():
        assert auth._is_blocked("", sub=owner_sub, database=mdb) is False
        assert auth._is_blocked("kite@example.com", database=mdb) is False


def test_cleanup_deletes_admin_log_older_than_365_days(make_app):
    """cli.cleanup removes admin_log entries older than 365 days and keeps newer ones."""
    from app import cli

    app = make_app()
    mdb = db.mongo(app.config)
    now = clock.now()

    old_id = mdb["admin_log"].insert_one({
        "at": now - 365 * 86400 - 1, "email": "ops@example.com", "owner_id": 1,
        "route": "/old", "status": "done", "changes": [],
    }).inserted_id
    edge_id = mdb["admin_log"].insert_one({
        "at": now - 365 * 86400, "email": "ops@example.com", "owner_id": 1,
        "route": "/edge", "status": "done", "changes": [],
    }).inserted_id
    keep_id = mdb["admin_log"].insert_one({
        "at": now - 364 * 86400, "email": "ops@example.com", "owner_id": 1,
        "route": "/keep", "status": "done", "changes": [],
    }).inserted_id

    cli.cleanup(app.config["DATA_DIR"], app.config["BACKUP_DAYS"], database=mdb)

    assert mdb["admin_log"].find_one({"_id": old_id}) is None
    assert mdb["admin_log"].find_one({"_id": edge_id}) is None
    assert mdb["admin_log"].find_one({"_id": keep_id}) is not None
