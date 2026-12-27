"""K3: a yes is recorded once and nothing can rewrite it."""
import sqlite3

import pytest

from app import db
from conftest import Owner, Visitor, approve_extra, dump, race, visit


@pytest.fixture
def record(owner):
    project = owner.project()
    item = owner.extra(project)
    client = visit(owner, item)
    client.ask("Does it include copy?")
    question = owner.one("SELECT id FROM questions")
    owner.post(f"/questions/{question}/reply", {"reply": "Yes"})
    assert client.approve("Neha Sharma").status_code == 303
    return owner, project, item, client


def snapshot(owner, item):
    return (owner.one("SELECT title, details, price_paise, status, closed_at, valid_until, "
                      "link_hash FROM items WHERE id=?", item),
            owner.one("SELECT * FROM approvals WHERE item_id=?", item))


def test_two_approvals_at_once_give_one_row(owner):
    project = owner.project()
    for attempt in range(5):
        item = owner.extra(project, title=f"e{attempt}")
        link = owner.link(item)
        first, second = Visitor(owner.app, link), Visitor(owner.app, link)
        shown = first.shown()
        results = race(owner.app, lambda: first.approve("Neha", shown),
                       lambda: second.approve("Rahul", shown))
        assert [r.status_code for r in results] == [303, 303]
        assert owner.one("SELECT COUNT(*) FROM approvals WHERE item_id=?", item) == 1
        assert owner.status(item) == "approved"


def test_second_name_is_ignored(record):
    owner, _project, item, client = record
    response = client.approve("Someone Else", shown="0" * 64)
    assert response.status_code == 303
    assert owner.one("SELECT approver_name FROM approvals WHERE item_id=?", item) == "Neha Sharma"
    page = client.text()
    assert "Already confirmed" in page and "Yes, go ahead" not in page
    assert client.decline("no").status_code == 409
    assert owner.status(item) == "approved"


def test_every_post_route_leaves_an_approved_item_alone(record):
    owner, project, item, client = record
    question = owner.one("SELECT id FROM questions")
    before = snapshot(owner, item)
    ids = {"item_id": item, "project_id": project, "client_id": owner.one("SELECT id FROM clients"),
           "question_id": question, "token": client.link.rsplit("/", 1)[1],
           "paste_id": 1}
    form = {"title": "changed", "price": "1", "name": "Other", "shown": "0" * 64, "text": "q",
            "reply": "r", "reason": "x", "do": "send", "agreed_price": "1", "included": "x",
            "project": str(project), "contact": "c", "business_name": "Kite Studio",
            "phone": "9800000000", "gst_mode": "including", "current": "wrong", "password": "wrong"}
    tried = 0
    for rule in owner.app.url_map.iter_rules():
        if "POST" not in rule.methods or rule.endpoint in ("settings.logout", "public.signup",
                                                           "public.login", "public.recover"):
            continue
        with owner.app.test_request_context():
            from flask import url_for
            path = url_for(rule.endpoint, **{name: ids[name] for name in rule.arguments})
        if rule.endpoint.startswith("client."):
            client.web.post(path, data=form)
        else:
            owner.post(path, form)
        tried += 1
        assert snapshot(owner, item) == before, rule.rule
    assert tried >= 25


@pytest.mark.parametrize("sql", [
    "UPDATE items SET title='x' WHERE id=:item",
    "UPDATE items SET price_paise=1 WHERE id=:item",
    "UPDATE items SET details='x' WHERE id=:item",
    "UPDATE items SET status='sent' WHERE id=:item",
    "UPDATE items SET status='withdrawn' WHERE id=:item",
    "UPDATE items SET closed_at=1 WHERE id=:item",
    "UPDATE items SET id=999 WHERE id=:item",
    "UPDATE items SET rowid=999 WHERE id=:item",
    "DELETE FROM items WHERE id=:item",
    "DELETE FROM items",
    "DELETE FROM projects",
    "DELETE FROM clients",
    "INSERT OR REPLACE INTO items(id,workspace_id,project_id,kind,status,title,price_paise,gst_mode,"
    "created_at) SELECT id,workspace_id,project_id,'extra','draft','x',1,'excluding',0 FROM items "
    "WHERE id=:item",
    "UPDATE approvals SET approver_name='x' WHERE item_id=:item",
    "UPDATE approvals SET approver_name=approver_name",
    "UPDATE approvals SET approved_at=1",
    "UPDATE approvals SET shown_json='{}'",
    "UPDATE approvals SET item_id=999",
    "UPDATE approvals SET workspace_id=999",
    "UPDATE approvals SET rowid=999",
    "UPDATE OR REPLACE approvals SET approver_name='x'",
    "UPDATE OR IGNORE approvals SET approver_name='x'",
    "DELETE FROM approvals WHERE item_id=:item",
    "DELETE FROM approvals",
    "INSERT OR REPLACE INTO approvals SELECT item_id,workspace_id,'x',approved_at,'{}' FROM approvals",
    "REPLACE INTO approvals SELECT item_id,workspace_id,'x',approved_at,'{}' FROM approvals",
    "INSERT OR IGNORE INTO approvals SELECT item_id,workspace_id,'x',approved_at,'{}' FROM approvals",
    "INSERT INTO approvals VALUES(:item,1,'x',1,'{}') ON CONFLICT(item_id) DO UPDATE SET approver_name='x'",
    "UPDATE questions SET reply='changed'",
    "UPDATE questions SET text='changed'",
    "DELETE FROM questions",
    "UPDATE projects SET agreed_paise=1",
    "UPDATE projects SET delivery_date='2030-01-01'",
])
def test_direct_sql_is_stopped_by_the_database(record, sql):
    owner, _project, item, _client = record
    before = dump(owner.app, owner.id)
    conn = db.connect(db.path(owner.app.config["DATA_DIR"]))
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql, {"item": item} if ":item" in sql else {})
    finally:
        conn.close()
    assert dump(owner.app, owner.id) == before


def test_deleting_the_workspace_passes_the_guards(record, app):
    owner, project, _item, _client = record
    other = Owner(app, "other", "Other")
    approve_extra(other, other.project())
    kept = dump(app, other.id)
    gone = owner.id
    conn = db.connect(db.path(app.config["DATA_DIR"]))
    conn.execute("DELETE FROM workspaces WHERE id=?", (gone,))
    conn.close()
    assert all(rows == [] for rows in dump(app, gone).values())
    assert dump(app, other.id) == kept


@pytest.mark.parametrize("name", ["", "   ", "12345", "!!", "x" * 81])
def test_approver_needs_a_real_name(owner, name):
    item = owner.extra(owner.project())
    response = visit(owner, item).approve(name)
    assert response.status_code == 400
    assert "Type your name so we know who said yes." in response.get_data(as_text=True)
    assert owner.one("SELECT COUNT(*) FROM approvals") == 0


@pytest.mark.parametrize("name", ["नेहा शर्मा", "O'Brien {x} <script>", "Zoë 🎉"])
def test_names_come_through_safely(owner, name):
    item = owner.extra(owner.project())
    client = visit(owner, item)
    assert client.approve(name).status_code == 303
    html = client.open().get_data(as_text=True)
    assert "<script>" not in html.replace('<script src=', '')
    assert owner.one("SELECT approver_name FROM approvals") == name
    assert name in client.text().replace("&lt;", "<").replace("&gt;", ">") or "<script>" in name


def test_stale_figures_are_refused_then_accepted(owner):
    import json
    project = owner.project()
    first = owner.extra(project, title="First", price="1000")
    second = owner.extra(project, title="Second", price="2000")
    client = visit(owner, second)
    stale = client.shown()

    def expect_change(shown):
        response = client.approve("Neha", shown)
        assert response.status_code == 409
        assert "Something changed while you were reading." in response.get_data(as_text=True)
        assert 'value="Neha"' in response.get_data(as_text=True)
        assert owner.one("SELECT COUNT(*) FROM approvals WHERE item_id=?", second) == 0

    visit(owner, first).approve()            # another extra approved
    expect_change(stale)
    stale = client.shown()
    client.ask("When?")
    owner.post(f"/questions/{owner.one('SELECT id FROM questions')}/reply", {"reply": "Soon"})
    expect_change(stale)
    stale = client.shown()
    owner.ok(owner.post(f"/projects/{project}/edit", {"title": "Renamed site"}))
    expect_change(stale)

    fresh = client.approve("Neha", stale)    # the page sent with the 409 carries the new figures
    assert fresh.status_code == 409
    from conftest import shown_in
    assert client.approve("Neha", shown_in(fresh.get_data(as_text=True))).status_code == 303
    stored = json.loads(owner.one("SELECT shown_json FROM approvals WHERE item_id=?", second))
    assert stored["total_before"] == 5100000 and stored["total_after"] == 5300000
    assert stored["project"] == "Renamed site" and stored["thread"][0]["reply"] == "Soon"
    from app import offer
    assert offer.fingerprint(stored) == shown_in(fresh.get_data(as_text=True))


def test_project_price_edit_changes_the_offer(owner):
    project = owner.project()
    item = owner.extra(project)
    client = visit(owner, item)
    stale = client.shown()
    owner.ok(owner.post(f"/projects/{project}/edit", {"title": "S", "agreed_price": "60000"}))
    assert client.approve("Neha", stale).status_code == 409
    assert "New total if you say yes ₹64,000" in client.text()
