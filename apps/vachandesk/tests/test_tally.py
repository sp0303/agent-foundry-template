"""K1, K5, K6: the same figures everywhere."""
import pytest

from app import tally
from conftest import Visitor, approve_extra, visit


def row(id, kind="extra", status="approved", price=0, confirms=None, value=0, free=0, days=0):
    return {"id": id, "kind": kind, "status": status, "price_paise": price, "confirms_id": confirms,
            "value_paise": value, "no_charge": free, "extra_days": days}


@pytest.mark.parametrize("rows,total", [
    ([], 100),
    ([row(1, price=5), row(2, price=7, status="declined"), row(3, price=9, status="sent")], 105),
    ([row(1, "noted", "noted", 5)], 105),
    ([row(1, "noted", "removed", 5)], 100),
    ([row(1, "scope", "approved", 500)], 100),
    # A question about a note: waiting counts once, yes counts once, no stops counting.
    ([row(1, "noted", "noted", 5), row(2, status="sent", price=5, confirms=1)], 105),
    ([row(1, "noted", "noted", 5), row(2, status="withdrawn", price=5, confirms=1)], 105),
    ([row(1, "noted", "noted", 5), row(2, price=5, confirms=1)], 105),
    ([row(1, "noted", "noted", 5), row(2, status="declined", price=5, confirms=1)], 100),
])
def test_what_counts(rows, total):
    assert tally.total(100, tally.counted(rows)) == total


def test_goodwill_and_unbilled():
    rows = [row(1, price=5), row(2, value=300, free=1), row(3, price=7)]
    live = tally.counted(rows)
    assert tally.goodwill(live) == 300
    assert [r["id"] for r in tally.unbilled(live, {1: 0})] == [3]


@pytest.mark.parametrize("start,days,end", [
    ("2026-07-10", [2, 3], "2026-07-15"),
    ("2026-01-30", [3], "2026-02-02"),
    ("2028-02-28", [1], "2028-02-29"),
    ("2026-02-28", [1], "2026-03-01"),
    ("2026-12-31", [1], "2027-01-01"),
    ("2026-07-10", [], "2026-07-10"),
    (None, [4], None),
])
def test_delivery(start, days, end):
    assert tally.delivery(start, [row(i, days=d) for i, d in enumerate(days)]) == end


def test_k1_same_total_everywhere(owner):
    project = owner.project(price="50000")
    approve_extra(owner, project, price="4000", title="Landing page")
    approve_extra(owner, project, price="2500", title="Banner set")
    declined = owner.extra(project, price="9000", title="Video")
    visit(owner, declined).decline("too much")
    waiting = owner.extra(project, price="1000", title="Flyer")

    home = owner.text("/")
    assert "Now ₹56,500" in home
    assert "₹6,500 approved, not billed yet" in home
    page = owner.text(f"/projects/{project}")
    assert "True total ₹56,500" in page and "+ Approved extras (2) + ₹6,500" in page
    statement = owner.text(f"/projects/{project}/statement")
    assert "Total ₹56,500" in statement and "Video" not in statement and "Flyer" not in statement
    client = visit(owner, waiting).text()
    assert "Total so far ₹56,500" in client and "New total if you say yes ₹57,500" in client


def test_k5_no_charge(owner):
    project = owner.project(price="54000")
    item = owner.extra(project, price="3000", title="Extra revision", no_charge="1")
    before = visit(owner, item).text()
    assert "No charge" in before and "Usually ₹3,000" in before and "Total stays ₹54,000" in before
    assert "You're saying yes to this at no charge." in before
    assert visit(owner, item).approve().status_code == 303
    page = owner.text(f"/projects/{project}")
    assert "True total ₹54,000" in page and "Goodwill given away: ₹3,000" in page
    assert "Mark billed" not in page
    assert "₹3,000 in work you didn't charge for" in owner.text("/")
    assert "Extra revision" not in owner.get("/unbilled.csv").get_data(as_text=True)
    assert "No charge (value ₹3,000)" in owner.text(f"/projects/{project}/statement")
    assert owner.post(f"/items/{item}/billed").status_code == 409


def test_k6_delivery_for_both(owner):
    project = owner.project(delivery_date="2026-07-10")
    first = approve_extra(owner, project, title="A", extra_days="2")
    first_link = visit(owner, first)
    second = owner.extra(project, title="B", extra_days="3")
    client = visit(owner, second)
    assert "Delivery moves from 12 July to 15 July." in client.text()
    client.approve()
    assert "Delivery 15 July" in client.text()
    assert "Delivery 15 July (was 10 July)" in owner.text(f"/projects/{project}")
    assert "Delivery 15 July 2026" in owner.text(f"/projects/{project}/statement")
    # The first link keeps the figures it was approved with.
    assert "Delivery 12 July" in first_link.text() and "15 July" not in first_link.text()


def test_no_delivery_date_omits_the_row(owner):
    item = owner.extra(owner.project(), extra_days="2")
    assert "Delivery" not in visit(owner, item).text()


def test_billed_and_undo(owner):
    project = owner.project()
    item = approve_extra(owner, project)
    response = owner.post(f"/items/{item}/billed", {"from": "home"})
    assert response.location == "/"
    home = owner.text("/")
    assert "Marked as billed." in home and "Undo" in home and "All billed. Nice." in home
    assert owner.post(f"/items/{item}/billed").status_code == 303  # idempotent
    assert owner.one("SELECT COUNT(*) FROM billings") == 1
    owner.post(f"/items/{item}/unbilled", {"from": "project"})
    owner.post(f"/items/{item}/unbilled")
    assert "₹4,000 approved, not billed yet" in owner.text("/")
    waiting = owner.extra(project, title="W")
    assert owner.post(f"/items/{waiting}/billed").status_code == 409
