"""K7: two workspaces never see or change each other."""
import re
from pathlib import Path

import pytest
from flask import url_for

from conftest import Owner, approve_extra, dump, visit

APP = Path(__file__).resolve().parents[1] / "app"


def full_workspace(owner, tag):
    """One of every record type."""
    client = owner.client(name=f"{tag}-client", email=f"{tag}@example.com")
    project = owner.project(title=f"{tag}-project", client_id=client)
    approved = approve_extra(owner, project, title=f"{tag}-approved")
    owner.ok(owner.post(f"/items/{approved}/billed"))
    waiting = owner.extra(project, title=f"{tag}-waiting")
    visit(owner, waiting).ask(f"{tag}-question")
    draft = owner.extra(project, title=f"{tag}-draft", do="draft")
    noted = owner.noted(project, title=f"{tag}-noted")
    question = owner.one("SELECT id FROM questions WHERE workspace_id=?", owner.id)
    return {"client_id": [client], "project_id": [project],
            "item_id": [approved, waiting, draft, noted], "question_id": [question]}


@pytest.fixture
def two(app):
    a, b = Owner(app, "aaa", "A Studio"), Owner(app, "bbb", "B Studio")
    return a, full_workspace(a, "AAA"), b, full_workspace(b, "BBB")


FORM = {"title": "stolen", "price": "1", "name": "x", "contact": "x", "agreed_price": "1",
        "reply": "stolen", "do": "send", "from": "project"}


def rules_with_ids(app):
    return [r for r in app.url_map.iter_rules() if r.arguments - {"filename", "token"}]


def test_every_route_with_an_id_hides_the_other_workspace(two, app):
    a, ids, b, _ = two
    before = dump(app, a.id)
    covered = 0
    for rule in rules_with_ids(app):
        names = list(rule.arguments)
        if names == ["owner_id"]:
            assert rule.endpoint.startswith("admin."), f"non-admin owner_id route: {rule.rule}"
            with app.test_request_context():
                path = url_for(rule.endpoint, owner_id=a.id)
            for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
                response = b.get(path) if method == "GET" else b.post(path, FORM)
                assert response.status_code == 404, (method, path, response.status_code)
                assert "AAA" not in response.get_data(as_text=True)
                covered += 1
            continue
        assert len(names) == 1 and names[0] in ids, f"route not covered: {rule.rule}"
        for value in ids[names[0]]:
            with app.test_request_context():
                path = url_for(rule.endpoint, **{names[0]: value})
            for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
                response = b.get(path) if method == "GET" else b.post(path, FORM)
                assert response.status_code == 404, (method, path, response.status_code)
                assert "AAA" not in response.get_data(as_text=True)
                covered += 1
    assert covered >= 45
    assert dump(app, a.id) == before


def test_token_routes_are_the_only_other_variable_routes(app):
    token_routes = {r.rule for r in app.url_map.iter_rules() if "token" in r.arguments}
    assert token_routes == {"/c/<token>", "/c/<token>/approve", "/c/<token>/decline",
                            "/c/<token>/question"}


def test_lists_and_downloads_are_separate(two):
    _a, _ids, b, _ = two
    for path in ("/", "/clients", "/settings", "/unbilled.csv", "/extras/new", "/extras/noted/new"):
        body = b.get(path).get_data(as_text=True)
        assert "AAA" not in body and "BBB" in body or path == "/settings", path
    assert b"AAA" not in b.get("/settings/export").data


def test_foreign_ids_in_forms_and_queries(two, app):
    a, ids, b, _ = two
    before = dump(app, a.id)
    theirs = str(ids["project_id"][0])
    for bad in (theirs, "999999", "-1", "1 OR 1=1", "١"):
        assert b.post("/extras/new", {"project": bad, "title": "t", "price": "1"}).status_code == 404
        assert b.post("/extras/noted/new", {"project": bad, "title": "t", "price": "1",
                                            "agreed_on": "2026-06-20"}).status_code == 404
    assert b.get(f"/extras/new?project={theirs}").status_code == 404
    assert b.get(f"/extras/noted/new?project={theirs}").status_code == 404
    mine = str(two[3]["project_id"][0])
    before_b = dump(app, b.id)
    b.ok(b.post("/extras/new", {"project": mine, "title": "t", "price": "1", "workspace_id": a.id,
                                "confirms_id": ids["item_id"][3], "replaces_id": ids["item_id"][1]}))
    assert dump(app, a.id) == before
    newest = b.one("SELECT * FROM items ORDER BY id DESC LIMIT 1")
    assert newest["workspace_id"] == b.id
    assert newest["confirms_id"] is None and newest["replaces_id"] is None
    assert len(dump(app, b.id)["items"]) == len(before_b["items"]) + 1


def test_store_refuses_an_unscoped_query(app):
    from app.store import WorkspaceStore
    with pytest.raises(ValueError):
        WorkspaceStore(None, 1).query("SELECT * FROM items")


def test_no_raw_connections_outside_the_allowed_modules():
    allowed = {
        "db.py", "store.py", "auth.py", "links.py", "cli.py",
        "admin.py",
        "helper/__init__.py", "helper/usage.py", "helper/routes.py",
    }
    raw = re.compile(
        r"\.execute(many|script)?\(|sqlite3|pymongo|MongoClient|db\.mongo\(|db\.get\(\)\.|db\.connect\(|\.conn\b"
    )
    offenders = [
        (f.relative_to(APP).as_posix(), line)
        for f in APP.rglob("*.py")
        if f.relative_to(APP).as_posix() not in allowed
        for line in f.read_text().splitlines()
        if raw.search(line)
    ]
    assert offenders == []


def test_client_routes_hand_templates_no_rows():
    source = (APP / "client.py").read_text()
    for call in re.findall(r"render_template\((.*?)\)", source, re.S):
        assert not re.search(r"\b(item|store|record|project)\s*=", call)
