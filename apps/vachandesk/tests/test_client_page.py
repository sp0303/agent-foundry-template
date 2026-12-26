"""K8 and the client page states: opening it records nothing."""
import pytest

from app import db
from conftest import Owner, Visitor, text_of, visit

ROBOT = "WhatsApp/2.23.20.0 A"


def whole_database(app):
    conn = db.connect(db.path(app.config["DATA_DIR"]))
    try:
        names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return {n: [tuple(r) for r in conn.execute(f"SELECT * FROM {n}")] for n in names}
    finally:
        conn.close()


@pytest.fixture
def states(owner, fake_clock):
    project = owner.project(delivery_date="2026-07-10")
    made = {}
    made["expired"] = owner.extra(project, title="expired", valid_until="2026-06-20")
    fake_clock.forward(days=1)
    for name in ("open", "approved", "declined", "withdrawn", "updating", "replaced"):
        made[name] = owner.extra(project, title=name)
    links = {name: owner.link(item) for name, item in made.items()}
    Visitor(owner.app, links["approved"]).approve()
    Visitor(owner.app, links["declined"]).decline("No budget")
    owner.post(f"/items/{made['withdrawn']}/withdraw")
    owner.post(f"/items/{made['updating']}/revise")
    new = int(owner.post(f"/items/{made['replaced']}/revise").location.split("/")[-2])
    owner.post(f"/items/{new}/send")
    links["noted"] = None
    return owner, links


WORDS = {
    "open": "Needs your yes by",
    "approved": "Already confirmed",
    "declined": "You said no to this.",
    "expired": "This one has expired.",
    "withdrawn": "took this one back",
    "updating": "is updating this",
    "replaced": "newer version of this",
}


@pytest.mark.parametrize("name", list(WORDS))
def test_each_state_and_no_writes(states, fake_clock, name):
    owner, links = states
    fake_clock.forward(seconds=7200)  # an owner GET would now touch the session
    before = whole_database(owner.app)
    robot = owner.app.test_client().get(links[name], headers={"User-Agent": ROBOT})
    head = owner.app.test_client().head(links[name], headers={"User-Agent": ROBOT})
    mine = owner.web.get(links[name])
    mine_head = owner.web.head(links[name])
    assert [r.status_code for r in (robot, head, mine, mine_head)] == [200] * 4
    assert whole_database(owner.app) == before
    page = text_of(robot)
    assert WORDS[name] in page
    assert ("Yes, go ahead" in page) == (name == "open")
    assert "Yes, go ahead" not in text_of(mine)
    assert "This is what your client sees" in text_of(mine)
    assert robot.headers["X-Robots-Tag"] == "noindex, nofollow"
    assert robot.headers["Cache-Control"] == "private, no-store"
    assert "Set-Cookie" not in robot.headers
    assert "This is a written record" in page


def test_stamps(states):
    owner, links = states
    for name, word in (("approved", "PAKKA"), ("declined", "NO"), ("expired", "EXPIRED"),
                       ("replaced", "REPLACED"), ("withdrawn", "WITHDRAWN")):
        html = owner.app.test_client().get(links[name]).get_data(as_text=True)
        assert f'aria-hidden="true">{word}</div>' in html, name
    assert "PAKKA" not in owner.app.test_client().get(links["open"]).get_data(as_text=True)


def test_done_heading_only_after_a_real_yes(owner):
    client = visit(owner, owner.extra(owner.project()))
    assert "Done." not in text_of(client.open("?done=1"))
    response = client.approve()
    assert response.location.endswith("?done=1")
    assert "Done. It's confirmed." in text_of(client.open("?done=1"))
    assert "Already confirmed" in client.text()


def test_decline_with_reason_and_double_tap(owner):
    item = owner.extra(owner.project())
    client = visit(owner, item)
    assert client.decline("Too costly <b>now</b>").status_code == 303
    assert "You said no to this." in text_of(client.open("?done=1"))
    assert "Too costly <b>now</b>" in client.text()
    assert "<b>now</b>" not in client.open().get_data(as_text=True)
    assert client.decline("again").status_code == 303
    assert owner.one("SELECT decline_reason FROM items") == "Too costly <b>now</b>"
    assert "Already answered" in client.text()
    assert "Too costly" in owner.text(f"/items/{item}")
    assert client.decline("x" * 501).status_code == 400


def test_not_found(app):
    for path in ("/c/" + "a" * 26, "/c/short", "/c/ABC", "/c/x/y"):
        response = app.test_client().get(path)
        assert response.status_code == 404
        assert "This link doesn't work." in text_of(response).replace("&#39;", "'")


def test_wrong_sender_is_refused(owner):
    item = owner.extra(owner.project())
    link = owner.link(item)
    client = Visitor(owner.app, link)
    shown = client.shown()
    for path, data in (("/approve", {"name": "N", "shown": shown}), ("/decline", {}),
                       ("/question", {"text": "q"})):
        assert owner.web.post(link + path, data=data).status_code == 403
        for site in ("cross-site", "same-site"):
            response = client.web.post(link + path, data=data, headers={"Sec-Fetch-Site": site})
            assert response.status_code == 403
    assert owner.status(item) == "sent"
    other = Owner(owner.app, "other", "Other")  # another business's session is just a visitor
    response = other.web.post(link + "/approve", data={"name": "N", "shown": shown},
                              headers={"Sec-Fetch-Site": "same-origin"})
    assert response.status_code == 303


def test_works_with_no_cookies_at_all(owner):
    link = owner.link(owner.extra(owner.project()))
    bare = owner.app.test_client(use_cookies=False)
    from conftest import shown_in
    shown = shown_in(bare.get(link).get_data(as_text=True))
    assert bare.post(link + "/approve", data={"name": "Neha", "shown": shown},
                     headers={"Sec-Fetch-Site": "none"}).status_code == 303


def test_save_failure_says_nothing_was_recorded(owner, monkeypatch):
    from app import items
    item = owner.extra(owner.project())
    client = visit(owner, item)
    shown = client.shown()

    def broken(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(items.offer, "fingerprint", broken)
    response = client.web.post(client.link + "/approve", data={"name": "N", "shown": shown})
    assert response.status_code == 500 and "Nothing was recorded" in text_of(response)
    assert owner.one("SELECT COUNT(*) FROM approvals") == 0


def test_page_shows_only_its_own_item(owner):
    project = owner.project(title="Website")
    other = owner.extra(project, title="SECRET-OTHER-TITLE", price="1234")
    visit(owner, other).approve("OTHER-APPROVER")
    owner.noted(project, title="SECRET-NOTE-TITLE", note="SECRET-PRIVATE-NOTE")
    owner.project(title="SECRET-PROJECT", client_id=1)
    page = visit(owner, owner.extra(project, title="Mine")).open().get_data(as_text=True)
    assert "SECRET" not in page and "OTHER-APPROVER" not in page
    assert "Website" in page and "Mine" in page
