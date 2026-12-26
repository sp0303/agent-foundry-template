"""Kara H2: everything that can grow has a ceiling, and no page is quadratic in it."""
import io
import json
import re
import time
import zipfile

from app import items
from conftest import Owner, text_of


def limited(make_app, **plan):
    limits = {"projects": 50, "extras": 1000, **plan}
    return Owner(make_app(PLANS_JSON=json.dumps({"free": limits})))


def new_id(response):
    return int(re.search(r"/items/(\d+)", response.location).group(1))


def test_a_new_version_counts_towards_the_extras_limit(make_app):
    owner = limited(make_app, extras=2)
    item = owner.extra(owner.project())
    second = new_id(owner.ok(owner.post(f"/items/{item}/revise")))
    owner.ok(owner.post(f"/items/{second}/send"))
    response = owner.post(f"/items/{second}/revise")
    assert response.status_code == 409 and "limit for extras" in text_of(response)
    assert owner.one("SELECT COUNT(*) FROM items") == 2
    assert owner.status(second) == "sent"  # nothing was withdrawn


def test_asking_to_confirm_a_note_counts_towards_the_extras_limit(make_app):
    owner = limited(make_app, extras=1)
    note = owner.noted(owner.project())
    assert owner.post(f"/items/{note}/confirm").status_code == 409
    assert owner.one("SELECT COUNT(*) FROM items") == 1


def test_one_extra_has_at_most_so_many_versions(make_app):
    owner = limited(make_app, versions=3)
    item = owner.extra(owner.project())
    for _ in range(2):
        item = new_id(owner.ok(owner.post(f"/items/{item}/revise")))
        owner.ok(owner.post(f"/items/{item}/send"))
    response = owner.post(f"/items/{item}/revise")
    assert response.status_code == 409 and "version" in text_of(response)
    assert owner.one("SELECT COUNT(*) FROM items") == 3 and owner.status(item) == "sent"


def test_the_starting_scope_has_the_same_version_ceiling(make_app):
    owner = limited(make_app, versions=2)
    project = owner.project()
    for _ in range(2):
        item = new_id(owner.ok(owner.post(f"/projects/{project}/scope")))
        owner.ok(owner.post(f"/items/{item}/withdraw"))
    assert owner.post(f"/projects/{project}/scope").status_code == 409
    assert owner.one("SELECT COUNT(*) FROM items") == 2


def test_the_version_ceiling_is_fifty_by_default(app):
    assert app.config["PLANS"]["free"]["versions"] == 50
    assert app.config["PLANS"]["free"]["clients"] == 200


def test_clients_have_a_limit_and_keep_what_was_typed(make_app):
    owner = limited(make_app, clients=1)
    owner.client()
    response = owner.post("/clients/new", {"name": "Second Shop", "contact": "Ravi", "phone": "",
                                           "email": ""})
    assert response.status_code == 409
    html = response.get_data(as_text=True)
    assert 'value="Second Shop"' in html and "limit for clients" in text_of(response)
    response = owner.post("/extras/new", {
        "project": "new", "client_name": "Third Shop", "contact": "Asha",
        "phone": "", "project_title": "Shopfront", "agreed_price": "100",
        "title": "Extra poster", "price": "50", "do": "draft"})
    assert response.status_code == 409, text_of(response)
    assert "Third Shop" in response.get_data(as_text=True)
    assert owner.one("SELECT COUNT(*) FROM clients") == 1


def test_later_versions_are_found_in_one_pass():
    def rows(n):
        return [{"id": k, "replaces_id": k - 1 or None, "status": "draft",
                 "sent_at": None if k == n else 1} for k in range(1, n + 1)]

    later = items.later_by_id(rows(4))
    assert sorted(v["status"] for v in later[1]) and len(later[1]) == 2
    assert [v["id"] for v in later[3]] == [4] and later[4] == []
    start = time.perf_counter()
    assert len(items.later_by_id(rows(40000))[1]) == 2
    assert time.perf_counter() - start < 1.0  # quadratic work takes minutes here


def test_only_one_download_at_a_time_for_each_business(app, owner):
    other = Owner(app, "other", "Other")
    first = owner.web.get("/settings/export", buffered=False)
    assert first.status_code == 200
    second = owner.get("/settings/export")
    assert second.status_code == 429 and "already" in text_of(second)
    assert other.get("/settings/export").status_code == 200
    first.close()
    assert owner.get("/settings/export").status_code == 200


def test_the_download_is_streamed_from_disk(owner):
    owner.extra(owner.project(), details="लंबा विवरण " * 50)
    response = owner.web.get("/settings/export", buffered=False)
    assert response.is_streamed and int(response.headers["Content-Length"]) > 0
    bundle = zipfile.ZipFile(io.BytesIO(response.get_data()))
    data = json.loads(bundle.read("data.json"))
    assert data["items"][0]["details"].startswith("लंबा") and data["approvals"] == []
    assert "link_hash" not in data["items"][0]
    assert bundle.read("csv/items.csv").startswith("\ufeff".encode())
    response.close()
