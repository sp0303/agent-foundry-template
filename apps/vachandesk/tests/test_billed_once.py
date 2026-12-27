"""Money billed on an answer that was then set aside is never suggested a second time."""
import csv
import io
import random
import re

import pytest

from conftest import text_of, visit

NOTE = 2000
HELD = "Not marked. You already billed money for this, on an answer that was set aside."


def item_in(response):
    return int(re.search(r"/items/(\d+)", response.location).group(1))


def csv_total(owner):
    text = owner.get("/unbilled.csv").get_data().decode("utf-8-sig")
    return sum(float(r["Amount (INR)"]) for r in csv.DictReader(io.StringIO(text)))


def not_billed(owner, project):
    """What every screen offers to bill, in rupees. They must agree."""
    words = re.search(r"Not billed yet: ₹([\d,]+)", owner.text(f"/projects/{project}")).group(1)
    amount = int(words.replace(",", ""))
    headline = re.search(r'class="headline"><b[^>]*>₹([\d,]+)<',
                         owner.get("/").get_data(as_text=True)).group(1)
    assert int(headline.replace(",", "")) == amount == csv_total(owner)
    return amount


def buttons(owner, path, item):
    return f'/items/{item}/billed"' in owner.get(path).get_data(as_text=True)


def confirmation_billed_and_set_aside(owner):
    project = owner.project()
    note = owner.noted(project)
    ask = item_in(owner.ok(owner.post(f"/items/{note}/confirm")))
    owner.ok(owner.post(f"/items/{ask}/send"))
    assert visit(owner, ask).approve().status_code == 303
    owner.ok(owner.post(f"/items/{ask}/billed"))
    owner.ok(owner.post(f"/items/{ask}/set-aside", {"reason": "not them"}))
    return project, note, ask


def test_the_note_is_not_offered_while_its_set_aside_confirmation_is_billed(owner):
    project, note, ask = confirmation_billed_and_set_aside(owner)
    assert not_billed(owner, project) == 0
    assert "True total ₹52,000" in owner.text(f"/projects/{project}")
    for path in (f"/items/{note}", f"/projects/{project}", "/"):
        assert not buttons(owner, path, note), path
        assert "You billed ₹2,000 for this, and that answer was set aside" in owner.text(path)
    response = owner.post(f"/items/{note}/billed")
    page = response.get_data(as_text=True)
    assert response.status_code == 409 and HELD in text_of(response)
    assert f"/items/{ask}/unbilled" in page and f'href="/items/{ask}"' in page
    assert owner.one("SELECT COUNT(*) FROM billings") == 1
    said = text_of(owner.undo(ask, follow_redirects=True))
    assert "Billing undone. What you noted is back in the unbilled list." in said
    assert not_billed(owner, project) == NOTE and buttons(owner, f"/items/{note}", note)
    owner.ok(owner.post(f"/items/{note}/billed"))


@pytest.mark.parametrize("price,owed", [("2000", 0), ("2600", 600), ("1500", 0)])
def test_a_new_yes_offers_only_what_was_not_billed_before(owner, price, owed):
    project, _note, ask = confirmation_billed_and_set_aside(owner)
    new = item_in(owner.ok(owner.post(f"/items/{ask}/revise")))
    owner.ok(owner.post(f"/items/{new}/edit", {
        "title": "Logo tweak", "price": price, "extra_days": "0",
        "valid_until": "2026-06-27", "do": "send"}))
    assert visit(owner, new).approve().status_code == 303
    assert not_billed(owner, project) == owed
    for path in (f"/items/{new}", f"/projects/{project}", "/"):
        assert buttons(owner, path, new) == bool(owed), path
    if not owed:
        assert owner.post(f"/items/{new}/billed").status_code == 409
    said = text_of(owner.undo(ask, follow_redirects=True))
    assert "Billing undone. The newer version is now in the unbilled list." in said
    assert not_billed(owner, project) == int(price)


def revised_yes(owner, item, price):
    new = item_in(owner.ok(owner.post(f"/items/{item}/revise")))
    owner.ok(owner.post(f"/items/{new}/edit", {
        "title": "Logo tweak", "price": price, "extra_days": "0",
        "valid_until": "2026-06-27", "do": "send"}))
    assert visit(owner, new).approve().status_code == 303
    return new


def billing_of(owner, item):
    return str(owner.one("SELECT id FROM billings WHERE item_id=?", item))


def undo_buttons(owner, project, *ids):
    """Every billing that some page offers to undo."""
    paths = ["/", f"/projects/{project}", *(f"/items/{i}" for i in ids)]
    return {b for path in paths for b in re.findall(
        r'name="billing" value="(\d+)"', owner.get(path).get_data(as_text=True))}


@pytest.mark.parametrize("start", ["extra", "note", "note set aside"])
def test_billings_on_the_same_work_are_undone_newest_first(owner, start):
    project = owner.project()
    ids = []
    if start == "extra":
        first = owner.extra(project, "Logo tweak", "2000")
        assert visit(owner, first).approve().status_code == 303
        owner.ok(owner.post(f"/items/{first}/billed"))
        stale = billing_of(owner, first)  # a form drawn before anything else was billed
        owner.ok(owner.post(f"/items/{first}/set-aside", {"reason": "not them"}))
        later = revised_yes(owner, first, "3000")
        ids = [first, later]
    else:
        first = owner.noted(project)
        ask = item_in(owner.ok(owner.post(f"/items/{first}/confirm")))
        owner.ok(owner.post(f"/items/{first}/billed"))
        stale = billing_of(owner, first)
        owner.ok(owner.post(f"/items/{ask}/edit", {
            "title": "Logo tweak", "price": "3000", "extra_days": "0",
            "valid_until": "2026-06-27", "do": "send"}))
        assert visit(owner, ask).approve().status_code == 303
        later = ask
        ids = [first, ask]
    owner.ok(owner.post(f"/items/{later}/billed"))  # the ₹1,000 difference
    if start == "note set aside":
        owner.ok(owner.post(f"/items/{later}/set-aside", {"reason": "not them"}))
    newest = billing_of(owner, later)
    assert undo_buttons(owner, project, *ids) == {newest}
    response = owner.post(f"/items/{first}/unbilled", {"billing": stale, "from": "home"})
    assert response.status_code == 409
    assert "Not undone. Undo the later billing first." in text_of(response)
    assert f'href="/items/{later}"' in response.get_data(as_text=True)
    assert owner.one("SELECT COUNT(*) FROM billings") == 2
    if start == "extra":  # the same billing, named from the other version's page
        assert owner.post(f"/items/{later}/unbilled", {"billing": stale}).status_code in (303, 409)
        assert owner.one("SELECT COUNT(*) FROM billings") == 2
    if start == "note set aside":
        for path in ("/", f"/items/{first}", f"/projects/{project}"):
            assert "You billed ₹1,000 for this" in owner.text(path), path
            assert "You billed ₹3,000" not in owner.text(path), path
    owner.ok(owner.undo(later))
    assert undo_buttons(owner, project, *ids) == {stale}
    if start != "note set aside":
        assert not_billed(owner, project) == 1000
    owner.ok(owner.post(f"/items/{first}/unbilled", {"billing": stale}))
    assert owner.one("SELECT COUNT(*) FROM billings") == 0
    assert not_billed(owner, project) == (2000 if start == "note set aside" else 3000)


def test_a_refused_notes_billing_is_not_removed_from_under_a_later_one(owner):
    project = owner.project()
    note = owner.noted(project)
    owner.ok(owner.post(f"/items/{note}/billed"))
    ask = item_in(owner.ok(owner.post(f"/items/{note}/confirm")))
    owner.ok(owner.post(f"/items/{ask}/edit", {
        "title": "Logo tweak", "price": "3000", "extra_days": "0",
        "valid_until": "2026-06-27", "do": "send"}))
    assert visit(owner, ask).approve().status_code == 303
    owner.ok(owner.post(f"/items/{ask}/billed"))
    owner.ok(owner.post(f"/items/{ask}/set-aside", {"reason": "not them"}))
    again = item_in(owner.ok(owner.post(f"/items/{ask}/send-again")))
    assert visit(owner, again).decline().status_code == 303
    assert owner.post(f"/items/{note}/remove").status_code == 409
    assert owner.one("SELECT COUNT(*) FROM billings") == 2
    owner.ok(owner.undo(ask))
    assert owner.one("SELECT COUNT(*) FROM billings") == 1
    owner.ok(owner.post(f"/items/{note}/remove"))
    assert owner.status(note) == "removed"


@pytest.mark.parametrize("price,more", [("3000", ""), ("2000", ""), ("1500", "₹500")])
def test_a_new_yes_settles_the_warning(owner, price, more):
    project = owner.project()
    old = owner.extra(project, "Logo tweak", "2000")
    assert visit(owner, old).approve().status_code == 303
    owner.ok(owner.post(f"/items/{old}/billed"))
    owner.ok(owner.post(f"/items/{old}/set-aside", {"reason": "not them"}))
    new = revised_yes(owner, old, price)
    csv_words = owner.get("/unbilled.csv").get_data().decode("utf-8-sig")
    for words in (owner.text("/"), owner.text(f"/projects/{project}"),
                  owner.text(f"/items/{new}"), csv_words):
        assert "answer was set aside" not in words and "bill it twice" not in words
    fact = "You billed ₹2,000 for this, and that answer was set aside"
    assert fact in owner.text(f"/items/{old}")
    later = owner.text(f"/items/{new}")
    if more:
        for words in (owner.text("/"), later, owner.text(f"/projects/{project}"), csv_words):
            assert f"You billed {more} more than agreed" in words
        existing = billing_of(owner, old)
        for path in ("/", f"/projects/{project}", f"/items/{new}"):
            assert existing in re.findall(
                r'name="billing" value="(\d+)"', owner.get(path).get_data(as_text=True)), path
        assert undo_buttons(owner, project, new) == {existing}
        response = owner.post(f"/items/{new}/unbilled", {"billing": existing})
        assert response.status_code == 303
        assert owner.one("SELECT COUNT(*) FROM billings") == 0
        assert not_billed(owner, project) == 1500
    else:
        assert "₹2,000 of this is already billed" in later and "more than agreed" not in later


class Model:
    """The same work, kept with nothing but lists: the note (if any), its versions, and the money
    that has really been asked for."""

    def __init__(self, owner, noted):
        self.owner = owner
        self.project = owner.project()
        self.note = owner.noted(self.project) if noted else None
        self.note_billed = False
        self.ledger = {}  # item id -> rupees billed by that press
        if noted:
            first = item_in(owner.ok(owner.post(f"/items/{self.note}/confirm")))
            owner.ok(owner.post(f"/items/{first}/send"))
        else:
            first = owner.extra(self.project, "Logo tweak", str(NOTE))
        self.versions = [{"id": first, "price": NOTE, "state": "open", "billed": False}]

    @property
    def last(self):
        return self.versions[-1]

    def set_aside_billed(self):
        return [v["price"] for v in self.versions if v["state"] == "set_aside" and v["billed"]]

    def covered(self):
        """How far the billing of the note and of set-aside answers already reaches."""
        return max(self.set_aside_billed() + [NOTE if self.note_billed else 0])

    def version_billed(self):
        last = self.last
        return last["billed"] or (self.note_billed and last["price"] <= NOTE)

    def offered(self):
        last = self.last
        if last["state"] == "approved":
            return 0 if self.version_billed() else max(0, last["price"] - self.covered())
        if self.note is None or last["state"] == "no" or self.note_billed or self.set_aside_billed():
            return 0
        return NOTE

    def bill_version(self):
        last, offered = self.last, self.offered()
        if last["state"] != "approved":
            return
        billed = self.version_billed()
        status = self.owner.post(f"/items/{last['id']}/billed").status_code
        if billed:
            assert status == 303
        elif offered:
            assert status == 303
            last["billed"], self.ledger[last["id"]] = True, offered
        else:
            assert status == 409

    def bill_note(self):
        if self.note is None:
            return
        counted = self.last["state"] not in ("approved", "no")
        offered = self.offered() if counted else 0
        status = self.owner.post(f"/items/{self.note}/billed").status_code
        if counted and (self.note_billed or offered):
            assert status == 303
            if not self.note_billed:
                self.note_billed, self.ledger[self.note] = True, offered
        else:
            assert status == 409

    def undo(self, rng):
        if not self.ledger:
            return
        item = rng.choice(sorted(self.ledger))
        billing = self.owner.one("SELECT id FROM billings WHERE item_id=?", item)
        response = self.owner.post(f"/items/{item}/unbilled", {"billing": str(billing)})
        if item != list(self.ledger)[-1]:
            assert response.status_code == 409
            assert self.owner.one("SELECT COUNT(*) FROM billings") == len(self.ledger)
            return
        self.owner.ok(response)
        del self.ledger[item]
        if item == self.note:
            self.note_billed = False
        else:
            next(v for v in self.versions if v["id"] == item)["billed"] = False

    def answer(self, rng):
        last = self.last
        if last["state"] != "open":
            return
        client = visit(self.owner, last["id"])
        if rng.random() < 0.2:
            assert client.decline().status_code == 303
            last["state"] = "no"
        else:
            assert client.approve().status_code == 303
            last["state"] = "approved"

    def set_aside(self):
        if self.last["state"] in ("approved", "no"):
            self.owner.ok(self.owner.post(f"/items/{self.last['id']}/set-aside", {"reason": "r"}))
            self.last["state"] = "set_aside"

    def send_again(self, rng):
        if self.last["state"] != "set_aside":
            return
        price = rng.choice([NOTE - 500, NOTE, NOTE + 500, NOTE + 1000])
        old = self.last["id"]
        if price == self.last["price"]:
            new = item_in(self.owner.ok(self.owner.post(f"/items/{old}/send-again")))
        else:
            new = item_in(self.owner.ok(self.owner.post(f"/items/{old}/revise")))
            self.owner.ok(self.owner.post(f"/items/{new}/edit", {
                "title": "Logo tweak", "price": str(price), "extra_days": "0",
                "valid_until": "2026-06-27", "do": "send"}))
        self.versions.append({"id": new, "price": price, "state": "open", "billed": False})

    def check(self, trail):
        offered = not_billed(self.owner, self.project)
        assert offered == self.offered(), trail
        current = self.last["price"] if self.last["state"] == "approved" else NOTE
        assert not offered or offered <= current - sum(self.ledger.values()), trail
        last = self.last
        agreed = (last["price"] if last["state"] == "approved"
                  else NOTE if self.note is not None and last["state"] != "no"
                  else 0)
        held_note = (self.note is not None and last["state"] != "approved"
                     and bool(self.set_aside_billed()))
        if held_note:
            assert offered == 0, trail
            assert "that answer was set aside" in self.owner.text("/"), trail
        else:
            assert offered == max(0, agreed - sum(self.ledger.values())), trail
        page = self.owner.text(f"/projects/{self.project}")
        warn = bool(self.set_aside_billed()) and last["state"] != "approved"
        assert ("that answer was set aside" in page) == warn, trail


MOVES = ["answer", "bill_version", "bill_note", "undo", "set_aside", "send_again"]


@pytest.mark.parametrize("noted", [True, False])
@pytest.mark.parametrize("seed", range(12))
def test_money_is_never_suggested_twice_in_any_order(owner, seed, noted):
    rng = random.Random(seed)
    model = Model(owner, noted)
    trail = []
    for _ in range(30):
        move = rng.choice(MOVES)
        trail.append(move)
        action = getattr(model, move)
        action(rng) if move in ("undo", "answer", "send_again") else action()
        model.check((seed, trail))
