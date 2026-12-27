"""Kara H2: everything that can grow has a ceiling, and no page is quadratic in it."""
import io
import json
import os
import re
import time
import zipfile

import pytest

from app import home, items
from app.cli import cleanup
from conftest import Owner, text_of, visit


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


def section(page, heading, following):
    return page.split(heading, 1)[1].split(following, 1)[0]


def test_home_lists_are_capped_while_totals_count_everything(owner):
    project = owner.project()
    for n in range(23):
        owner.extra(project, title=f"Waiting number {n:02d}", price="100")
    for n in range(22):
        owner.noted(project, title=f"Owed number {n:02d}", price="10")
    home = owner.text("/")
    assert home.count("Waiting number") == 20 and home.count("Owed number") == 20
    assert "₹220" in home and "across 22 extras" in home and "23 waiting" in home
    assert "Show all 23" in home and "Show all 22" in home
    html = owner.get("/").get_data(as_text=True)
    assert 'href="/?show=waiting#waiting"' in html and 'href="/?show=owed#unbilled"' in html
    everything = owner.text("/?show=waiting")
    assert everything.count("Waiting number") == 23 and everything.count("Owed number") == 20


def test_show_all_is_paged_so_home_is_never_huge(owner, monkeypatch):
    monkeypatch.setattr(home, "SHORT", 2)
    monkeypatch.setattr(home, "LONG", 3)
    project = owner.project()
    for n in range(7):
        item = owner.extra(project, title=f"Entry {n}")
        visit(owner, item).ask(f"Question {n}")
    home_page = owner.text("/")
    assert home_page.count("Question ") == 2 and "Show all 7" in home_page
    seen = []
    for number in (1, 2, 3):
        page = owner.text(f"/?show=questions&page={number}")
        seen += re.findall(r"Question \d", page)
    assert sorted(seen) == [f"Question {n}" for n in range(7)]
    assert "Next" in owner.text("/?show=questions") and "Previous" in owner.text("/?show=questions&page=3")
    for odd in ("page=0", "page=-4", "page=99", "page=x", "page=" + "9" * 40, "show=nothing"):
        assert owner.get("/?show=questions&" + odd).status_code == 200, odd


@pytest.mark.parametrize("name", ["closed", "over"])
def test_the_other_home_lists_are_capped_too(owner, monkeypatch, name):
    monkeypatch.setattr(home, "SHORT", 2)
    project = owner.project()
    for n in range(4):
        if name == "closed":
            visit(owner, owner.extra(project, title=f"Entry {n}")).decline("no")
        else:
            note = owner.noted(project, title=f"Entry {n}")
            owner.ok(owner.post(f"/items/{note}/billed"))
            ask = new_id(owner.ok(owner.post(f"/items/{note}/confirm")))
            owner.ok(owner.post(f"/items/{ask}/send"))
            visit(owner, ask).decline("no")
    page = owner.text("/")
    wanted = "Show all 4"
    assert wanted in page
    assert f"show={name}" in owner.get("/").get_data(as_text=True)


def test_export_lock_files_go_with_the_workspace(app, owner):
    data = app.config["DATA_DIR"]
    owner.get("/settings/export").get_data()
    path = os.path.join(data, f"export-{owner.id}.lock")
    assert os.path.exists(path)
    nonce, cred = owner.fresh_google()
    owner.ok(owner.post("/settings/delete", {"business_name": "Kite Studio",
                                             "nonce": nonce, "credential": cred}))
    assert not os.path.exists(path)


def test_a_lock_file_left_by_a_hand_deletion_is_cleared_at_the_next_start(app, owner):
    data = app.config["DATA_DIR"]
    owner.get("/settings/export").get_data()
    other = os.path.join(data, "export-999.lock")
    open(other, "w").close()
    with app.app_context():
        cleanup(data, 7)
    assert not os.path.exists(other)
    assert os.path.exists(os.path.join(data, f"export-{owner.id}.lock"))
