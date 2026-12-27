"""A billed note the client then turned down: the money billed must stay in sight."""
import csv
import io
import re

import pytest

from conftest import text_of, visit

WORDS = "You billed ₹2,000 for this, and the client said no"


def refused(owner):
    project = owner.project()
    note = owner.noted(project)
    owner.ok(owner.post(f"/items/{note}/billed"))
    response = owner.ok(owner.post(f"/items/{note}/confirm"))
    ask = int(re.search(r"/items/(\d+)", response.location).group(1))
    owner.ok(owner.post(f"/items/{ask}/send"))
    assert visit(owner, ask).decline("not mine").status_code == 303
    return project, note, ask


def rows(owner):
    text = owner.get("/unbilled.csv").get_data().decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


def shown_everywhere(owner, project, note, ask):
    return [WORDS in owner.text(path) for path in
            (f"/items/{note}", f"/items/{ask}", f"/projects/{project}", "/")]


def test_the_billed_money_stays_in_sight_and_out_of_the_total(owner):
    project, note, ask = refused(owner)
    assert shown_everywhere(owner, project, note, ask) == [True] * 4
    page = owner.text(f"/projects/{project}")
    assert "True total ₹50,000" in page and "Not billed yet: ₹0" in page
    assert "Download unbilled list" in owner.text("/")
    [row] = rows(owner)
    assert row["Confirmation"] == "Client said no" and row["Amount (INR)"] == "0.00"
    assert row["Billing note"] == WORDS and row["Approved by"] == ""


@pytest.mark.parametrize("move", ["unbilled", "remove"])
def test_it_goes_when_the_billing_is_undone_or_the_note_removed(owner, move):
    project, note, ask = refused(owner)
    assert f"/items/{note}/{move}" in owner.get(f"/items/{note}").get_data(as_text=True)
    owner.ok(owner.undo(note) if move == "unbilled" else owner.post(f"/items/{note}/{move}"))
    assert shown_everywhere(owner, project, note, ask) == [False] * 4
    assert rows(owner) == []
    assert owner.one("SELECT COUNT(*) FROM billings") == 0
    assert owner.status(ask) == "declined"


def test_undoing_a_refused_billing_does_not_claim_it_is_owed(owner):
    _project, note, _ask = refused(owner)
    page = text_of(owner.undo(note, follow_redirects=True))
    assert "Billing undone. Nothing is owed for this, because the client said no." in page
    assert "Put back in the unbilled list" not in page


@pytest.mark.parametrize("pressed_on", ["note", "ask"])
def test_undoing_under_a_no_charge_yes_does_not_claim_it_is_owed(owner, pressed_on):
    note = owner.noted(owner.project())
    owner.ok(owner.post(f"/items/{note}/billed"))
    response = owner.ok(owner.post(f"/items/{note}/confirm"))
    ask = int(re.search(r"/items/(\d+)", response.location).group(1))
    owner.ok(owner.post(f"/items/{ask}/edit", {
        "title": "Logo tweak", "no_charge": "1", "price": "2000", "extra_days": "0",
        "valid_until": "2026-06-27", "do": "send"}))
    assert visit(owner, ask).approve().status_code == 303
    item = note if pressed_on == "note" else ask
    page = text_of(owner.undo(item, follow_redirects=True))
    assert "Billing undone. Nothing is owed for this." in page
    assert "Put back in the unbilled list" not in page
    assert owner.one("SELECT COUNT(*) FROM billings") == 0
