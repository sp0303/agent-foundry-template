"""K14: a noted extra counts, is marked everywhere, and can never look like a yes."""
import sqlite3

import pytest

from app import db
from conftest import text_of, visit

WORDS = "Noted by you, not confirmed by the client"


@pytest.fixture
def noted(owner):
    project = owner.project(price="50000")
    item = owner.noted(project, title="Logo tweak", price="2000", note="Said on a call",
                       extra_days="1")
    return owner, project, item


def everywhere(owner, project, item):
    return ["/", f"/projects/{project}", f"/items/{item}", f"/projects/{project}/statement"]


def test_marked_everywhere_and_never_stamped(noted):
    owner, project, item = noted
    for path in everywhere(owner, project, item):
        html = owner.get(path).get_data(as_text=True)
        page = text_of(html)
        assert (WORDS in page or "not confirmed by the client" in page
                or "Noted by Kite Studio, not confirmed by link" in page), path
        assert "PAKKA" not in html, path
    assert WORDS in owner.text("/") and WORDS in owner.text(f"/items/{item}")
    home = owner.text("/")
    assert "₹2,000 agreed, not billed yet" in home
    assert "₹2,000 of this is noted by you, not confirmed by the client" in home
    assert "Now ₹52,000" in home
    csv = owner.get("/unbilled.csv").get_data(as_text=True)
    assert f'"{WORDS}",""' in csv and '"Approved by client"' not in csv
    statement = owner.text(f"/projects/{project}/statement")
    assert "Noted by Kite Studio, not confirmed by link" in statement
    assert "No approved extras yet." in statement and "Total ₹52,000" in statement
    assert "Said on a call" not in statement
    assert owner.get(f"/items/{item}/share").status_code == 409


def test_line_on_another_client_page(noted):
    owner, project, _item = noted
    other = owner.extra(project, title="Other", price="100")
    page = visit(owner, other).text()
    assert "Includes ₹2,000 noted by Kite Studio, not confirmed by link." in page
    assert "Said on a call" not in page and "Logo tweak" not in page


def test_database_refuses_an_approval(noted):
    owner, _project, item = noted
    conn = db.connect(db.path(owner.app.config["DATA_DIR"]))
    for sql in ("UPDATE items SET status='approved', closed_at=1 WHERE id=?",
                "UPDATE items SET status='sent' WHERE id=?",
                "INSERT INTO approvals VALUES(?,1,'x',1,'{}')"):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql, (item,))
    conn.close()


def confirm(owner, item):
    draft = int(owner.ok(owner.post(f"/items/{item}/confirm")).location.rsplit("/", 1)[1])
    assert owner.post(f"/items/{item}/confirm").status_code == 409
    owner.ok(owner.post(f"/items/{draft}/send"))
    return draft


def test_waiting_counts_once_and_yes_counts_once(noted):
    owner, project, item = noted
    ask = confirm(owner, item)
    client = visit(owner, ask)
    page = client.text()
    assert "Total so far ₹50,000" in page and "New total if you say yes ₹52,000" in page
    assert "noted by" not in page
    assert "True total ₹52,000" in owner.text(f"/projects/{project}")
    assert client.approve().status_code == 303
    after = owner.text(f"/projects/{project}")
    assert "True total ₹52,000" in after and "+ Approved extras (1) + ₹2,000" in after
    assert "Noted by you, not confirmed by the client (" not in after
    assert "The client has since confirmed this." in owner.text(f"/items/{item}")
    assert owner.post(f"/items/{item}/remove").status_code == 409
    assert owner.post(f"/items/{item}/billed").status_code == 409


def test_client_no_stops_counting(noted):
    owner, project, item = noted
    ask = confirm(owner, item)
    visit(owner, ask).decline("I never agreed")
    assert "True total ₹50,000" in owner.text(f"/projects/{project}")
    assert "The client said no. It no longer counts." in owner.text(f"/items/{item}")
    assert "Logo tweak" not in owner.get("/unbilled.csv").get_data(as_text=True)


def test_billed_carries_over(noted):
    owner, project, item = noted
    owner.ok(owner.post(f"/items/{item}/billed"))
    assert owner.post(f"/items/{item}/remove").status_code == 409
    ask = confirm(owner, item)
    visit(owner, ask).approve()
    assert "Billed on" in owner.text(f"/items/{ask}")  # read from the note's billing, not copied
    assert "Not billed yet: ₹0" in owner.text(f"/projects/{project}")
    assert "All billed" in owner.text("/")


def test_revised_confirmation_keeps_pointing_at_the_note(noted):
    owner, project, item = noted
    ask = confirm(owner, item)
    new = int(owner.post(f"/items/{ask}/revise").location.split("/")[-2])
    assert owner.one("SELECT confirms_id FROM items WHERE id=?", new) == item
    owner.ok(owner.post(f"/items/{new}/edit", {"title": "Logo", "price": "2500", "do": "send"}))
    visit(owner, new).approve()
    assert "True total ₹52,500" in owner.text(f"/projects/{project}")


def test_remove_takes_back_the_open_question(noted):
    owner, project, item = noted
    ask = confirm(owner, item)
    client = visit(owner, ask)
    owner.ok(owner.post(f"/items/{item}/remove"))
    assert owner.status(item) == "removed" and owner.status(ask) == "withdrawn"
    assert "took this one back" in client.text()
    assert "True total ₹50,000" in owner.text(f"/projects/{project}")
    assert owner.post(f"/items/{item}/remove").status_code == 409
    assert owner.post(f"/items/{item}/confirm").status_code == 409


def test_noted_form_errors(owner):
    project = owner.project()
    response = owner.post("/extras/noted/new", {"project": str(project), "title": "",
                                                "price": "0", "agreed_on": "2026-06-21"})
    assert response.status_code == 400
    page = text_of(response)
    assert "Say what the extra is." in page and "Pick today or an earlier date." in page
    assert owner.one("SELECT COUNT(*) FROM items") == 0
    assert owner.post("/extras/noted/new", {"title": "t", "price": "1",
                                            "agreed_on": "2026-06-20"}).status_code == 400
