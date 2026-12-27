"""Review findings: huge input must never end in a 500 or lose what was typed."""
import re

import pytest

from app import tally
from conftest import Owner, text_of

HUGE = "9" * 5000


@pytest.mark.parametrize("day", ["9999-12-31", "0001-01-01", "1999-12-31", "2037-01-01"])
def test_project_delivery_date_has_a_range(owner, day):
    client = owner.client()
    response = owner.post(f"/clients/{client}/projects/new",
                          {"title": "Far", "agreed_price": "100", "delivery_date": day})
    assert response.status_code == 400
    assert "Pick a date from 2000 onwards" in text_of(response)
    project = owner.project(client_id=client)
    response = owner.post(f"/projects/{project}/edit",
                          {"title": "Far", "agreed_price": "100", "delivery_date": day})
    assert response.status_code == 400 and day in response.get_data(as_text=True)


def test_agreed_on_has_a_floor(owner):
    project = owner.project()
    response = owner.post("/extras/noted/new", {"project": str(project), "title": "t",
                                                "price": "1", "agreed_on": "0001-01-01"})
    assert response.status_code == 400


def test_delivery_arithmetic_cannot_raise():
    rows = [{"extra_days": 365}]
    assert tally.delivery("9999-12-31", rows) == "9999-12-31"
    assert tally.delivery("2026-01-01", [{"extra_days": 10 ** 12}]) == "9999-12-31"


def test_a_stored_extreme_date_does_not_break_the_workspace(owner):
    project = owner.project(delivery_date="2026-07-10")
    owner.noted(project, extra_days="5")
    from app import db
    conn = db.connect(db.path(owner.app.config["DATA_DIR"]))
    conn.execute("UPDATE projects SET delivery_date='9999-12-31'")
    conn.close()
    for path in ("/", "/clients", f"/projects/{project}", f"/projects/{project}/statement",
                 f"/projects/{project}/edit"):
        assert owner.get(path).status_code == 200, path


@pytest.mark.parametrize("price", [HUGE, "1" * 30, "0" * 5000 + "1" * 20])
def test_huge_amounts_are_a_field_error(owner, price):
    project = owner.project()
    response = owner.post("/extras/new", {"project": str(project), "title": "Kept title",
                                          "price": price, "do": "send"})
    assert response.status_code == 400
    assert "Kept title" in response.get_data(as_text=True) and "Enter a price" in text_of(response)


@pytest.mark.parametrize("number", ["99999999999999999999", HUGE])
def test_huge_ids_are_not_found(owner, number):
    for path in ("/items/{}", "/items/{}/edit", "/items/{}/share", "/projects/{}",
                 "/projects/{}/statement", "/projects/{}/edit", "/clients/{}",
                 "/clients/{}/edit", "/clients/{}/projects/new"):
        assert owner.get(path.format(number)).status_code == 404, path
    for path in ("/items/{}/billed", "/items/{}/send", "/questions/{}/reply", "/projects/{}/scope"):
        assert owner.post(path.format(number)).status_code == 404, path
    assert owner.get(f"/extras/new?project={number}").status_code in (200, 404)
    assert owner.get(f"/extras/noted/new?project={number}").status_code in (200, 404)
    for path in ("/extras/new", "/extras/noted/new"):
        response = owner.post(path, {"project": number, "title": "t", "price": "1"})
        assert response.status_code == 404, path


@pytest.fixture
def full(make_app):
    owner = Owner(make_app(PLANS_JSON='{"free":{"projects":1,"extras":1}}'))
    project = owner.project()
    owner.extra(project)
    return owner, project


@pytest.mark.parametrize("path,data", [
    ("/extras/new", {"title": "TYPED TITLE", "price": "777", "details": "TYPED DETAILS"}),
    ("/extras/noted/new", {"title": "TYPED TITLE", "price": "777", "details": "TYPED DETAILS",
                           "note": "TYPED NOTE", "agreed_on": "2026-06-19"}),
])
def test_extra_limit_keeps_what_was_typed(full, path, data):
    owner, project = full
    response = owner.post(path, {"project": str(project), **data})
    html = response.get_data(as_text=True)
    assert response.status_code == 409 and "limit for extras" in text_of(response)
    for value in data.values():
        assert value in html
    assert re.search(rf'<option value="{project}"[^>]* selected>', html)


def test_project_limit_keeps_what_was_typed(make_app):
    owner = Owner(make_app(PLANS_JSON='{"free":{"projects":1,"extras":5}}'))
    owner.project()
    typed = {"title": "TYPED TITLE", "agreed_price": "777", "included": "TYPED SCOPE",
             "not_included": "TYPED NOT", "delivery_date": "2026-07-01"}
    response = owner.post("/clients/1/projects/new", typed)
    html = response.get_data(as_text=True)
    assert response.status_code == 409 and "limit for projects" in text_of(response)
    assert all(value in html for value in typed.values())
    typed = {"project": "new", "client_name": "TYPED CLIENT", "contact": "TYPED PERSON",
             "project_title": "TYPED PROJECT", "agreed_price": "5", "title": "TYPED TITLE",
             "price": "777"}
    response = owner.post("/extras/new", typed)
    html = response.get_data(as_text=True)
    assert response.status_code == 409 and "limit for projects" in text_of(response)
    assert all(value in html for key, value in typed.items() if key != "project")
    assert owner.one("SELECT COUNT(*) FROM clients") == 1
