"""K2: a sent version cannot be edited; a new version replaces it."""
import pytest

from conftest import Visitor, race, text_of, visit


def revise(owner, item):
    response = owner.ok(owner.post(f"/items/{item}/revise"))
    return int(response.location.split("/")[-2])


def test_old_link_updating_then_replaced(owner):
    project = owner.project()
    item = owner.extra(project, price="4000")
    old = visit(owner, item)
    stale = old.shown()
    assert owner.get(f"/items/{item}/edit").status_code == 409
    assert owner.post(f"/items/{item}/edit", {"title": "x", "price": "1"}).status_code == 409

    new = revise(owner, item)
    page = old.text()
    assert "Kite Studio is updating this." in page and "Yes, go ahead" not in page
    assert old.approve("Neha", stale).status_code == 409
    assert old.decline().status_code == 409 and old.ask("q").status_code == 409

    owner.ok(owner.post(f"/items/{new}/edit", {"title": "Two pages", "price": "6000", "do": "send"}))
    page = old.text()
    assert "There's a newer version of this." in page and "Old ₹4,000" in page
    assert "Total" not in page
    link = owner.link(new)
    assert f'href="{link}"' in old.open().get_data(as_text=True)
    assert "₹6,000" in Visitor(owner.app, link).text()
    assert old.approve("Neha", stale).status_code == 409
    assert owner.one("SELECT COUNT(*) FROM approvals") == 0
    assert "I've updated Two pages" in owner.text(f"/items/{new}/share")


def test_deleted_draft_leaves_it_withdrawn(owner):
    item = owner.extra(owner.project())
    old = visit(owner, item)
    stale = old.shown()
    new = revise(owner, item)
    owner.ok(owner.post(f"/items/{new}/delete"))
    assert "Kite Studio took this one back." in old.text()
    assert old.approve("Neha", stale).status_code == 409
    revise(owner, item)  # can be tried again


def test_withdrawn(owner):
    item = owner.extra(owner.project())
    old = visit(owner, item)
    stale = old.shown()
    owner.ok(owner.post(f"/items/{item}/withdraw"))
    assert "took this one back" in old.text()
    assert old.approve("Neha", stale).status_code == 409
    assert owner.post(f"/items/{item}/withdraw").status_code == 409


def test_cannot_revise_twice_or_approved(owner):
    item = owner.extra(owner.project())
    visit(owner, item).approve()
    assert owner.post(f"/items/{item}/revise").status_code == 409
    declined = owner.extra(owner.one("SELECT id FROM projects"), title="B")
    visit(owner, declined).decline("no")
    revise(owner, declined)
    assert owner.post(f"/items/{declined}/revise").status_code == 409


@pytest.mark.parametrize("action", ["withdraw", "revise"])
def test_yes_first_then_the_owner_is_told(owner, action):
    item = owner.extra(owner.project())
    visit(owner, item).approve()
    response = owner.post(f"/items/{item}/{action}")
    assert response.status_code == 409 and "They've just said yes" in text_of(response)
    assert owner.status(item) == "approved"
    assert owner.one("SELECT COUNT(*) FROM items") == 1


@pytest.mark.parametrize("action", ["withdraw", "revise"])
def test_owner_first_then_the_yes_is_refused(owner, action):
    item = owner.extra(owner.project())
    client = visit(owner, item)
    stale = client.shown()
    owner.ok(owner.post(f"/items/{item}/{action}"))
    assert client.approve("Neha", stale).status_code == 409
    assert owner.one("SELECT COUNT(*) FROM approvals") == 0


@pytest.mark.parametrize("action", ["withdraw", "revise"])
def test_approve_racing_the_owner(owner, action):
    project = owner.project()
    for attempt in range(6):
        item = owner.extra(project, title=f"e{attempt}")
        client = visit(owner, item)
        stale = client.shown()
        token = owner.csrf()
        calls = [lambda: client.approve("Neha", stale),
                 lambda: owner.web.post(f"/items/{item}/{action}", data={"csrf": token})]
        if attempt % 2:
            calls.reverse()
        results = race(owner.app, *calls)
        codes = sorted(r.status_code for r in results)
        assert codes == [303, 409], codes
        approvals = owner.one("SELECT COUNT(*) FROM approvals WHERE item_id=?", item)
        versions = owner.one("SELECT COUNT(*) FROM items WHERE replaces_id=?", item)
        if owner.status(item) == "approved":
            assert (approvals, versions) == (1, 0)
        else:
            assert owner.status(item) == "withdrawn"
            assert (approvals, versions) == (0, 1 if action == "revise" else 0)


def test_approve_racing_the_new_version_being_sent(owner):
    """The new version's send and a yes on the old one: the old one is already closed."""
    item = owner.extra(owner.project())
    client = visit(owner, item)
    stale = client.shown()
    new = revise(owner, item)
    token = owner.csrf()
    results = race(owner.app, lambda: client.approve("Neha", stale),
                   lambda: owner.web.post(f"/items/{new}/send", data={"csrf": token}))
    assert [r.status_code for r in results] == [409, 303]
    assert owner.one("SELECT COUNT(*) FROM approvals") == 0


def test_starting_scope(owner, fake_clock):
    project = owner.project(included="5 pages", not_included="Photos", delivery_date="2026-07-10")
    first = int(owner.ok(owner.post(f"/projects/{project}/scope")).location.split("/")[-2])
    again = int(owner.post(f"/projects/{project}/scope").location.split("/")[-2])
    assert first == again  # an open one is reused
    assert owner.post(f"/projects/{project}/edit",
                      {"title": "x", "agreed_price": "1"}).status_code == 409
    client = visit(owner, first)
    page = client.text()
    assert "Here's what we agreed to start" in page and "5 pages" in page and "Photos" in page
    assert "You're saying yes to starting at ₹50,000 (excluding GST)." in page
    fake_clock.forward(days=9)
    second = int(owner.post(f"/projects/{project}/scope").location.split("/")[-2])
    assert second != first and owner.status(first) == "withdrawn"
    assert "There's a newer version" in client.text()
    assert visit(owner, second).approve().status_code == 303
    assert owner.post(f"/projects/{project}/scope").status_code == 409
    assert "Starting scope confirmed by Neha Sharma" in owner.text(f"/projects/{project}/statement")
    assert owner.one("SELECT first_approval_at FROM workspaces") is None  # extras only
