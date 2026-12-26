"""K4: good through 23:59 IST on the last day, by the server's clock."""
import pytest

from app import items
from conftest import visit


@pytest.mark.parametrize("status,later,now,state", [
    ("draft", [], 0, "draft"),
    ("sent", [], 99, "open"),
    ("sent", [], 100, "expired"),
    ("approved", [("sent", 1)], 500, "approved"),
    ("declined", [], 0, "declined"),
    ("declined", [("sent", 1)], 0, "replaced"),
    ("withdrawn", [("draft", None)], 0, "updating"),
    ("withdrawn", [], 0, "withdrawn"),
    ("sent", [("draft", None)], 500, "expired"),
    ("sent", [("sent", 1)], 500, "replaced"),
    ("noted", [], 0, "noted"),
])
def test_view_state(status, later, now, state):
    versions = [{"status": s, "sent_at": at} for s, at in later]
    assert items.view_state({"status": status, "expires_at": 100}, versions, now) == state


def test_last_second_is_a_yes(owner, fake_clock):
    item = owner.extra(owner.project(), valid_until="2026-06-30")
    client = visit(owner, item)
    fake_clock.set(2026, 6, 30, 23, 59, 59)
    assert "Needs your yes by 30 June" in client.text()
    assert client.approve().status_code == 303
    assert "30 June 2026, 11:59 pm IST" in client.text()


def test_midnight_is_too_late(owner, fake_clock):
    item = owner.extra(owner.project(), valid_until="2026-06-30")
    client = visit(owner, item)
    fake_clock.set(2026, 6, 30, 23, 59, 59)
    shown = client.shown()
    assert "Expires today" in owner.text("/")
    fake_clock.set(2026, 7, 1, 0, 0, 0)
    page = client.text()
    assert "This one has expired." in page and "It was open until 30 June 2026." in page
    assert "Yes, go ahead" not in page and "Total" not in page
    assert client.approve("Neha", shown).status_code == 409
    assert client.decline().status_code == 409 and client.ask("late?").status_code == 409
    assert owner.one("SELECT COUNT(*) FROM approvals") == 0
    home = owner.text("/")
    assert "Recently closed" in home and "Expired" in home and "Waiting for a yes" not in home
    assert "Expired" in owner.text(f"/items/{item}")
    assert owner.post(f"/items/{item}/withdraw").status_code == 409
    assert owner.post(f"/items/{item}/nudged").status_code == 409


def test_waiting_for_the_lock_cannot_let_a_late_yes_in(owner, fake_clock):
    """`now` is read after the write lock, so the database agrees with the clock."""
    import threading
    from app import db
    item = owner.extra(owner.project(), valid_until="2026-06-30")
    client = visit(owner, item)
    fake_clock.set(2026, 6, 30, 23, 59, 59)
    shown = client.shown()
    blocker = db.connect(db.path(owner.app.config["DATA_DIR"]))
    blocker.execute("BEGIN IMMEDIATE")
    result = []
    thread = threading.Thread(target=lambda: result.append(client.approve("Neha", shown)))
    thread.start()
    thread.join(0.15)
    fake_clock.set(2026, 7, 1, 0, 0, 0)
    blocker.execute("ROLLBACK")
    blocker.close()
    thread.join(10)
    assert result[0].status_code == 409


def test_date_limits(owner):
    project = owner.project()
    for bad in ("2026-06-19", "2027-07-01", "junk"):
        response = owner.post("/extras/new", {"project": str(project), "title": "t", "price": "1",
                                              "valid_until": bad})
        assert response.status_code == 400, bad
    item = owner.extra(project, do="draft", valid_until="2026-06-20")
    owner.ok(owner.get(f"/items/{item}"))


def test_old_draft_cannot_be_sent(owner, fake_clock):
    item = owner.extra(owner.project(), do="draft", valid_until="2026-06-21")
    fake_clock.forward(days=3)
    response = owner.post(f"/items/{item}/send")
    assert response.status_code == 400 and "date has passed" in response.get_data(as_text=True)
    assert owner.status(item) == "draft"
