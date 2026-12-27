"""Tests for helper_rules.target() and keeping secret client links away from the assistant."""
from flask import g

from app import db, helper_rules
from app.store import WorkspaceStore
from conftest import Owner, visit


def _call_target(app, workspace_id, path, values=None):
    with app.test_request_context(path, method="POST"):
        conn = db.open(workspace_id)
        g.store = WorkspaceStore(conn, workspace_id)
        try:
            return helper_rules.target(path, values or {})
        finally:
            db.close()


def test_share_page_is_forbidden_for_assistant():
    assert "extras.share" not in helper_rules.PAGES
    assert "extras.share" in helper_rules.NOT_ALLOWED


def test_every_ask_rule_has_a_plain_target(app, owner):
    other = Owner(app, login="other", business="Other Works")
    other_client_id = other.client(name="Secret Client")
    other_project_id = other.project(title="Secret Project", client_id=other_client_id)
    other_item_id = other.extra(other_project_id, title="Secret Extra", price="9999")

    client_id = owner.client(name="Mehta family", contact="Riya")
    project_id = owner.project(title="Mehta residence", price="50000", client_id=client_id)
    item_id = owner.extra(project_id, title="Pooja unit", price="38500", do="send")
    visit(owner, item_id).ask("Can this match the teak?")
    question_id = owner.one("SELECT id FROM questions WHERE item_id=?", item_id)

    samples = {
        "clients.edit": (f"/clients/{client_id}/edit", {}, ("Mehta family",)),
        "clients.project_new": (f"/clients/{client_id}/projects/new", {}, ("Mehta family",)),
        "projects.edit": (f"/projects/{project_id}/edit", {}, ("Mehta residence", "Mehta family")),
        "projects.scope": (f"/projects/{project_id}/scope", {}, ("Mehta residence", "Mehta family", "50,000")),
        "extras.new": ("/extras/new", {"project": str(project_id)}, ("Mehta residence", "Mehta family")),
        "extras.noted": ("/extras/noted/new", {"project": str(project_id)}, ("Mehta residence", "Mehta family")),
        "extras.edit": (f"/items/{item_id}/edit", {}, ("Pooja unit", "38,500", "Mehta residence", "Mehta family")),
        "extras.send": (f"/items/{item_id}/send", {}, ("Pooja unit", "38,500", "Mehta residence", "Mehta family")),
        "extras.wrong_person": (f"/items/{item_id}/wrong-person", {}, ("Pooja unit", "38,500", "Mehta residence", "Mehta family")),
        "extras.set_aside": (f"/items/{item_id}/set-aside", {}, ("Pooja unit", "38,500", "Mehta residence", "Mehta family")),
        "extras.send_again": (f"/items/{item_id}/send-again", {}, ("Pooja unit", "38,500", "Mehta residence", "Mehta family")),
        "extras.withdraw": (f"/items/{item_id}/withdraw", {}, ("Pooja unit", "38,500", "Mehta residence", "Mehta family")),
        "extras.revise": (f"/items/{item_id}/revise", {}, ("Pooja unit", "38,500", "Mehta residence", "Mehta family")),
        "extras.delete": (f"/items/{item_id}/delete", {}, ("Pooja unit", "38,500", "Mehta residence", "Mehta family")),
        "extras.confirm": (f"/items/{item_id}/confirm", {}, ("Pooja unit", "38,500", "Mehta residence", "Mehta family")),
        "extras.remove": (f"/items/{item_id}/remove", {}, ("Pooja unit", "38,500", "Mehta residence", "Mehta family")),
        "extras.billed": (f"/items/{item_id}/billed", {}, ("Pooja unit", "38,500", "Mehta residence", "Mehta family")),
        "extras.unbilled": (f"/items/{item_id}/unbilled", {}, ("Pooja unit", "38,500", "Mehta residence", "Mehta family")),
        "extras.reply": (f"/questions/{question_id}/reply", {}, ("Pooja unit", "38,500", "Mehta residence", "Mehta family")),
    }

    ask_endpoints = {name for name, mode in helper_rules.ACTIONS.items() if mode == "ask"}
    assert ask_endpoints == set(samples.keys())

    for endpoint, (path, values, expected) in samples.items():
        text = _call_target(app, owner.id, path, values)
        assert text and "\n" not in text, (endpoint, text)
        for piece in expected:
            assert piece in text, (endpoint, piece, text)

    # New extra with inline new client and project
    inline = _call_target(app, owner.id, "/extras/new", {
        "project": "new",
        "client_name": "Rao Homes",
        "project_title": "Kitchen loft",
    })
    assert "Rao Homes" in inline and "Kitchen loft" in inline and "\n" not in inline

    # Noted extra cannot create a new project inline
    assert _call_target(app, owner.id, "/extras/noted/new", {"project": "new"}) == ""

    # Unknown paths, "now" actions, and another workspace's records return ""
    assert _call_target(app, owner.id, "/clients/new", {"name": "New"}) == ""
    assert _call_target(app, owner.id, "/nope", {}) == ""
    assert _call_target(app, owner.id, f"/clients/{other_client_id}/edit", {}) == ""
    assert _call_target(app, owner.id, f"/projects/{other_project_id}/edit", {}) == ""
    assert _call_target(app, owner.id, f"/items/{other_item_id}/send", {}) == ""
    assert _call_target(app, owner.id, "/extras/new", {"project": str(other_project_id)}) == ""
