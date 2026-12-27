"""Second check: stale presses, money shown with no way to act on it, and layout guards."""
import re
from pathlib import Path

import pytest

from app.config import load
from conftest import approve_extra, csrf_in, make_id_token, nonce_in, text_of, visit

ROOT = Path(__file__).resolve().parents[1]
ALREADY = "That was already undone. Nothing changed."


def forms(owner, page, action):
    """The hidden fields of every form on `page` that posts to `action`."""
    html = owner.get(page).get_data(as_text=True)
    found = []
    for body in re.findall(rf'<form [^>]*action="{action}"[^>]*>(.*?)</form>', html, re.S):
        fields = dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', body))
        fields.pop("csrf")
        found.append(fields)
    return found


def press(owner, path, fields):
    return text_of(owner.web.post(path, data={"csrf": owner.csrf(), **fields},
                                  follow_redirects=True))


def billings(owner):
    return owner.one("SELECT COALESCE(GROUP_CONCAT(item_id), '') FROM billings")


def confirmed(owner, price="2500", **fields):
    """A ₹2,000 note, billed, then confirmed by the client at another price."""
    project = owner.project()
    note = owner.noted(project)
    owner.ok(owner.post(f"/items/{note}/billed"))
    response = owner.ok(owner.post(f"/items/{note}/confirm"))
    ask = int(re.search(r"/items/(\d+)", response.location).group(1))
    if fields:
        owner.ok(owner.post(f"/items/{ask}/edit", {"title": "Logo tweak", "price": "", 
                                                    "do": "draft", **fields}))
    elif price != "2000":
        owner.ok(owner.post(f"/items/{ask}/edit", {"title": "Logo tweak", "price": price,
                                                    "do": "draft"}))
    owner.ok(owner.post(f"/items/{ask}/send"))
    assert visit(owner, ask).approve().status_code == 303
    return project, note, ask


def test_a_second_press_of_undo_leaves_the_earlier_billing_alone(owner):
    _project, note, ask = confirmed(owner)
    owner.ok(owner.post(f"/items/{ask}/billed"))
    assert billings(owner) == f"{note},{ask}"
    *_, undo = forms(owner, f"/items/{ask}", f"/items/{ask}/unbilled")
    press(owner, f"/items/{ask}/unbilled", undo)
    assert billings(owner) == str(note)
    assert ALREADY in press(owner, f"/items/{ask}/unbilled", undo)
    assert billings(owner) == str(note)


def test_a_stale_undo_does_not_undo_a_newer_billing(owner):
    item = approve_extra(owner, owner.project())
    owner.ok(owner.post(f"/items/{item}/billed"))
    *_, stale = forms(owner, f"/items/{item}", f"/items/{item}/unbilled")
    press(owner, f"/items/{item}/unbilled", stale)
    owner.ok(owner.post(f"/items/{item}/billed"))
    assert ALREADY in press(owner, f"/items/{item}/unbilled", stale)
    assert billings(owner) == str(item)
    for fields in ({}, {"billing": "x"}, {"billing": "9" * 40}):
        assert ALREADY in press(owner, f"/items/{item}/unbilled", fields)


def test_an_undo_cannot_name_another_items_billing(owner):
    project = owner.project()
    first, second = approve_extra(owner, project), approve_extra(owner, project)
    owner.ok(owner.post(f"/items/{first}/billed"))
    *_, theirs = forms(owner, f"/items/{first}", f"/items/{first}/unbilled")
    press(owner, f"/items/{second}/unbilled", theirs)
    assert billings(owner) == str(first)


def test_marking_twice_bills_once_and_a_stale_amount_bills_nothing(owner):
    _project, note, ask = confirmed(owner)
    *_, mark = forms(owner, f"/items/{ask}", f"/items/{ask}/billed")
    assert mark["owed"] == "50000"  # only the difference
    *_, undo_note = forms(owner, f"/items/{ask}", f"/items/{ask}/unbilled")
    press(owner, f"/items/{ask}/unbilled", undo_note)  # now all ₹2,500 is owed
    page = press(owner, f"/items/{ask}/billed", mark)
    assert "The amount changed" in page and billings(owner) == ""
    *_, mark = forms(owner, f"/items/{ask}", f"/items/{ask}/billed")
    press(owner, f"/items/{ask}/billed", mark)
    press(owner, f"/items/{ask}/billed", mark)
    assert billings(owner) == str(ask)


@pytest.mark.parametrize("page", ["home", "project", "item"])
@pytest.mark.parametrize("price", ["1500", "free"])
def test_billed_more_than_agreed_can_always_be_undone(owner, page, price):
    if price == "free":
        project, note, ask = confirmed(owner, no_charge="1", price="2000")
    else:
        project, note, ask = confirmed(owner, price)
    path = {"home": "/", "project": f"/projects/{project}", "item": f"/items/{ask}"}[page]
    assert "more than agreed" in owner.text(path)
    *_, undo = forms(owner, path, f"/items/{ask}/unbilled")
    press(owner, f"/items/{ask}/unbilled", undo)
    assert billings(owner) == "" and "more than agreed" not in owner.text(path)


def restored_item(owner, app, noted=False):
    project = owner.project()
    if noted:
        note = owner.noted(project)
        response = owner.ok(owner.post(f"/items/{note}/confirm"))
        item = int(re.search(r"/items/(\d+)", response.location).group(1))
        owner.ok(owner.post(f"/items/{item}/send"))
    else:
        note, item = None, owner.extra(project)
    result = app.test_cli_runner().invoke(args=["after-restore"])
    assert result.exit_code == 0, result.output
    assert "Affected workspaces: 1" in result.output
    assert owner.get("/").location == "/welcome"
    html = owner.web.get("/login").get_data(as_text=True)
    csrf, nonce = csrf_in(html), nonce_in(html)
    cred = make_id_token(sub=owner.sub, email=owner.email, name=owner.name, nonce=nonce)
    response = owner.web.post("/login", data={"csrf": csrf, "nonce": nonce, "credential": cred})
    assert response.status_code == 303
    assert "Send these links again" in owner.text("/")
    return project, note, item


def new_version(owner, item):
    response = owner.ok(owner.post(f"/items/{item}/revise"))
    return int(re.search(r"/items/(\d+)", response.location).group(1))


def test_the_resend_list_clears_when_the_new_version_is_sent(app, owner):
    _p, _n, item = restored_item(owner, app)
    draft = new_version(owner, item)
    assert "Send these links again" in owner.text("/")  # not sent yet
    owner.ok(owner.post(f"/items/{draft}/send"))
    assert "Send these links again" not in owner.text("/")


def test_the_resend_list_clears_when_the_new_draft_is_deleted(app, owner):
    _p, _n, item = restored_item(owner, app)
    owner.ok(owner.post(f"/items/{new_version(owner, item)}/delete"))
    assert "Send these links again" not in owner.text("/")


def test_the_resend_list_clears_when_the_note_is_removed(app, owner):
    _p, note, _item = restored_item(owner, app, noted=True)
    owner.ok(owner.post(f"/items/{note}/remove"))
    assert "Send these links again" not in owner.text("/")


@pytest.mark.parametrize("text", [
    '{"free":5}', '{"free":null}', '{"free":[]}', '{"free":"x"}', '[]', '["free"]', '5', 'null',
    '"free"', '{}', '{"free":{}}', '{"free":{"projects":1,"extras":1},"pro":7}',
    '{"free":{"projects":1.5,"extras":1}}', '{"free":{"projects":true,"extras":1}}',
    '{"free":{"projects":1,"extras":1,"clients":null}}', "[" * 100_000, "not json"])
def test_a_wrong_plans_setting_gives_one_line(text):
    with pytest.raises(SystemExit) as stopped:
        load(environ={"PLANS_JSON": text})
    assert str(stopped.value).startswith("config: PLANS_JSON must look like")
    assert "\n" not in str(stopped.value)


def rules():
    css = re.sub(r"/\*.*?\*/", "", (ROOT / "app/static/app.css").read_text("utf-8"), flags=re.S)
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        properties = dict((name.strip(), value.strip()) for name, _, value in
                          (line.partition(":") for line in body.split(";")) if value)
        yield [" ".join(s.split()) for s in selectors.split(",")], properties


FIGURES = [".money", ".figure", ".figures b", ".price b", ".headline b", ".tally dd", ".sheet .num"]


@pytest.mark.parametrize("selector", FIGURES)
def test_money_is_never_allowed_to_wrap(selector):
    mine = [properties for selectors, properties in rules() if selector in selectors]
    assert any(p.get("white-space") == "nowrap" for p in mine), selector
    for properties in mine:
        assert properties.get("white-space", "nowrap") == "nowrap", selector
        assert properties.get("overflow-wrap", "normal") == "normal", selector
        assert properties.get("word-break", "normal") == "normal", selector


def test_statement_text_may_break_anywhere():
    mine = {s: p for selectors, p in rules() for s in selectors if s == ".sheet"}
    merged = [p for selectors, p in rules() if ".sheet" in selectors]
    assert mine and any(p.get("overflow-wrap") == "anywhere" for p in merged)
    assert not any(p.get("overflow-wrap") == "break-word" for selectors, p in rules()
                   if any(s.startswith(".sheet") for s in selectors))
