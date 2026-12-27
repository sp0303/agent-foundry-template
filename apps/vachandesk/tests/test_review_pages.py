"""Review findings: years, client-facing wording, the dock, and figures that stay whole."""
import csv
import io
import json
import re
import zipfile
from pathlib import Path

import pytest

from app import money
from conftest import Owner, approve_extra, visit, whole

PUBLIC_NOTE = "Noted by Kite Studio, not confirmed by link"
APP = Path(__file__).resolve().parents[1] / "app"


# ---- years -------------------------------------------------------------------------

def test_year_is_left_out_when_everything_is_this_year(owner):
    project = owner.project(delivery_date="2026-07-10")
    client = visit(owner, owner.extra(project, extra_days="3")).text()
    assert "moves from 10 July to 13 July." in client and "by 27 June " in client
    assert "Delivery 10 July" in owner.text(f"/projects/{project}")


def test_year_is_shown_when_dates_cross_it(app, fake_clock):
    fake_clock.set(2026, 12, 28, 10)
    owner = Owner(app)  # signed in at the new time
    project = owner.project(delivery_date="2026-12-30")
    item = owner.extra(project, extra_days="5")
    client = visit(owner, item)
    page = client.text()
    assert "moves from 30 December 2026 to 4 January 2027." in page
    assert "by 4 January 2027" in page
    client.approve()
    assert "Delivery 4 January 2027." in client.text()
    assert "Delivery 4 January 2027 (was 30 December 2026)" in owner.text(f"/projects/{project}")


def test_approved_pages_always_show_the_year(owner):
    project = owner.project(delivery_date="2026-07-10")
    item = approve_extra(owner, project, extra_days="3")
    assert "Delivery 13 July 2026." in visit(owner, item).text()
    assert "Delivery 13 July 2026." in owner.text(f"/items/{item}")
    assert "13 July 2026" in owner.text(f"/projects/{project}/statement")


# ---- what the client reads ---------------------------------------------------------

def test_client_facing_pages_name_the_business_for_noted_work(owner):
    project = owner.project()
    owner.noted(project)
    statement = owner.text(f"/projects/{project}/statement")
    client = visit(owner, owner.extra(project)).text()
    assert statement.count(PUBLIC_NOTE) >= 3  # heading, row and total line
    assert "noted by Kite Studio, not confirmed by link" in client
    assert "Noted by you" not in statement and "Noted by you" not in client
    for owners in ("/", f"/projects/{project}"):
        assert "noted by you, not confirmed by the client" in owner.text(owners).lower()


# ---- the dock ----------------------------------------------------------------------

def test_send_screen_and_statement_have_no_sticky_button(owner):
    project = owner.project()
    item = owner.extra(project)
    for path in (f"/items/{item}/share", f"/projects/{project}/statement"):
        assert "new-extra--wide" in owner.get(path).get_data(as_text=True), path
    assert "new-extra--wide" not in owner.get("/").get_data(as_text=True)


# ---- figures -----------------------------------------------------------------------

def test_long_figures_get_the_smaller_size(owner):
    project = owner.project(price="999999999.99")
    owner.noted(project, price="999999999.99")
    for path in (f"/projects/{project}", f"/projects/{project}/statement"):
        assert '<dd class="long">' in owner.get(path).get_data(as_text=True), path
    css = (APP / "static" / "app.css").read_text(encoding="utf-8")
    assert re.search(r"\.tally dd[^{]*\{[^}]*white-space: nowrap", css)
    assert re.search(r"\.sheet \.num[^{]*\{[^}]*overflow-wrap: normal", css)


# ---- gaps the review found by mutating the code ------------------------------------

def test_noted_days_move_the_delivery(owner):
    project = owner.project(delivery_date="2026-07-10")
    owner.noted(project, extra_days="4")
    assert "Delivery 14 July (was 10 July)" in owner.text(f"/projects/{project}")
    assert "moves from 14 July to 16 July" in visit(owner, owner.extra(project, extra_days="2")).text()


def test_revise_and_confirm_keep_the_extra_days(owner):
    project = owner.project()
    item = owner.extra(project, extra_days="6")
    owner.ok(owner.post(f"/items/{item}/revise"))
    assert owner.one("SELECT extra_days FROM items WHERE replaces_id=?", item) == 6
    note = owner.noted(project, extra_days="9")
    owner.ok(owner.post(f"/items/{note}/confirm"))
    assert owner.one("SELECT extra_days FROM items WHERE confirms_id=?", note) == 9


def test_phone_is_on_the_client_page_and_in_what_was_agreed(owner):
    project = owner.project()
    item = owner.extra(project)
    client = visit(owner, item)
    assert 'href="tel:+919800000000"' in client.open().get_data(as_text=True)
    shown = client.shown()
    owner.ok(owner.post("/settings", {"business_name": "Kite Studio", "phone": "98000 11111",
                                      "gst_mode": "excluding"}))
    assert client.approve(shown=shown).status_code == 409
    assert client.approve().status_code == 303
    record = json.loads(owner.one("SELECT shown_json FROM approvals WHERE item_id=?", item))
    assert record["phone"] == "919800011111"


def test_an_old_link_points_at_the_newest_version(owner):
    project = owner.project()
    first = owner.extra(project)
    old = visit(owner, first)
    newest = first
    for price in ("5000", "6000"):
        response = owner.ok(owner.post(f"/items/{newest}/revise"))
        newest = int(response.location.split("/items/")[1].split("/")[0])
        owner.ok(owner.post(f"/items/{newest}/edit", {"title": "Page", "price": price, "do": "send"}))
    html = old.open().get_data(as_text=True)
    assert f'href="{owner.link(newest)}"' in html


def test_home_goodwill_adds_every_project(owner):
    client = owner.client()
    for price in ("3000", "4000"):
        project = owner.project(client_id=client)
        approve_extra(owner, project, price=price, no_charge="1")
    assert "₹7,000 in work you didn't charge for" in owner.text("/")


def test_the_download_has_every_row_and_column(owner):
    project = owner.project()
    for number in range(4):
        approve_extra(owner, project, title=f"Extra {number}")
    owner.noted(project)
    archive = zipfile.ZipFile(io.BytesIO(owner.get("/settings/export").data))
    data = json.loads(archive.read("data.json"))
    with whole(owner.app) as conn:
        hidden = {"password_hash", "recovery_hash", "link_nonce", "link_hash", "form_key"}
        for table in ("workspaces", "clients", "projects", "items", "approvals", "questions",
                      "billings", "set_asides"):
            source = "items_now" if table == "items" else table  # items are downloaded from the view
            columns = [r[1] for r in conn.execute(f"PRAGMA table_info({source})") if r[1] not in hidden]
            count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            text = archive.read(f"csv/{table}.csv").decode("utf-8-sig")
            rows = list(csv.reader(io.StringIO(text)))
            assert rows[0] == columns and len(rows) == count + 1, table
            assert len(data[table]) == count and all(set(r) == set(columns) for r in data[table]), table


def test_the_unbilled_list_keeps_items_that_add_days(owner):
    project = owner.project()
    approve_extra(owner, project, title="With days", extra_days="2")
    owner.noted(project, title="Noted with days", extra_days="3")
    text = owner.get("/unbilled.csv").data.decode("utf-8-sig")
    assert "With days" in text and "Noted with days" in text


def test_typed_text_and_project_choice_survive_an_error(owner):
    first = owner.project(title="First")
    owner.project(title="Second")
    response = owner.post("/extras/new", {"project": str(first), "title": "My title",
                                          "price": "abc", "details": "My details"})
    html = response.get_data(as_text=True)
    assert response.status_code == 400 and "My details" in html and "My title" in html
    assert re.search(rf'<option value="{first}"[^>]* selected>', html)


def test_the_statement_lists_approved_extras_in_the_order_of_the_yes(owner, fake_clock):
    project = owner.project()
    for title in ("First agreed", "Second agreed", "Third agreed"):
        approve_extra(owner, project, title=title)
        fake_clock.forward(seconds=60)
    page = owner.text(f"/projects/{project}/statement")
    found = [page.index(title) for title in ("First agreed", "Second agreed", "Third agreed")]
    assert found == sorted(found)


@pytest.mark.parametrize("paise, words", [
    (100_00_00_000, "₹1,00,00,000"), (9_999_999_999_9, "₹99,99,99,999.99"),
    (4_00_00_01_499_96, "₹4,00,00,01,499.96")])
def test_money_is_grouped_the_indian_way_up_to_hundreds_of_crores(paise, words):
    assert money.fmt(paise) == words
