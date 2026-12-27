"""Kara M4 and M5: cutting off a link for good, and what a restore must not bring back."""
import os
import re
import shutil
import sqlite3
import threading

import pytest

from app import client
from app.cli import backup_now
from conftest import Owner, Visitor, approve_extra, csrf_in, make_id_token, nonce_in, text_of, visit, whole

GONE = "This link no longer works. Ask the business for a new one"
SECRET = ("One more landing page", "4,000", "Kite Studio", "Sharma")


def assert_gone(app, link):
    visitor = Visitor(app, link)
    for response in (visitor.open(), visitor.approve("Mallory", "0" * 64),
                     visitor.decline("no"), visitor.ask("who?")):
        page = text_of(response)
        assert response.status_code == 410 and GONE in page, (response.status_code, page)
        assert not any(word in page for word in SECRET)
        assert "/c/" not in response.get_data(as_text=True)


def new_id(response):
    return int(re.search(r"/items/(\d+)", response.location).group(1))


def cut(owner, item_id):
    """Press the button; returns the fresh link's share page address."""
    response = owner.ok(owner.post(f"/items/{item_id}/wrong-person"))
    assert "/share" in response.location
    return int(re.search(r"/items/(\d+)/share", response.location).group(1))


def test_wrong_person_cuts_every_earlier_link_and_gives_a_fresh_one(app, owner):
    first = owner.extra(owner.project())
    old = owner.link(first)
    second = new_id(owner.ok(owner.post(f"/items/{first}/revise")))
    owner.ok(owner.post(f"/items/{second}/send"))
    middle = owner.link(second)
    held = Visitor(app, middle).shown()
    assert "This link reached the wrong person" in owner.text(f"/items/{second}")
    assert cut(owner, second) == second
    fresh = owner.link(second)
    assert fresh not in (old, middle) and owner.status(second) == "sent"
    assert owner.one("SELECT COUNT(*) FROM items") == 2  # the same version, in place
    for link in (old, middle):
        assert_gone(app, link)
    assert Visitor(app, middle).approve("Mallory", held).status_code == 410
    assert Visitor(app, fresh).approve().status_code == 303
    for link in (old, middle):
        assert_gone(app, link)  # they never follow on to the new one
    assert owner.one("SELECT COUNT(*) FROM approvals") == 1


def test_a_cut_extra_can_be_cut_again(app, owner):
    item = owner.extra(owner.project())
    links = [owner.link(item)]
    for _ in range(2):
        cut(owner, item)
        links.append(owner.link(item))
    for link in links[:-1]:
        assert_gone(app, link)
    assert len(set(links)) == 3 and Visitor(app, links[-1]).open().status_code == 200


def test_a_fresh_link_needs_no_room_in_the_plan(make_app):
    app = make_app(PLANS_JSON='{"free":{"projects":1,"extras":1,"versions":1,"clients":1}}')
    owner = Owner(app)
    item = owner.extra(owner.project())
    old = owner.link(item)
    cut(owner, item)
    assert_gone(app, old)
    assert Visitor(app, owner.link(item)).approve().status_code == 303


@pytest.mark.parametrize("answer", ["approve", "decline"])
def test_an_answered_extra_gets_a_fresh_link_to_the_same_page(app, owner, answer):
    item = owner.extra(owner.project())
    link = owner.link(item)
    before = visit(owner, item)
    assert getattr(before, answer)().status_code == 303
    page = before.text()
    cut(owner, item)
    assert_gone(app, link)
    share = owner.text(f"/items/{item}/share")
    assert "new link" in share and "tap yes" not in share
    assert Visitor(app, owner.link(item)).text() == page
    assert owner.one("SELECT COUNT(*) FROM items") == 1


@pytest.mark.parametrize("move", ["approve", "decline", "ask"])
def test_an_answer_in_flight_on_a_cut_link_is_refused(app, owner, monkeypatch, move):
    item = owner.extra(owner.project())
    visitor = visit(owner, item)
    shown = visitor.shown()
    real = client._check_sender

    def cut_while_waiting():
        real()
        thread = threading.Thread(target=cut, args=(owner, item))
        thread.start()
        thread.join(20)

    monkeypatch.setattr(client, "_check_sender", cut_while_waiting)
    calls = {"approve": lambda: visitor.approve("Mallory", shown),
             "decline": lambda: visitor.decline("no"), "ask": lambda: visitor.ask("who?")}
    assert calls[move]().status_code == 410
    assert owner.status(item) == "sent"
    assert owner.one("SELECT COUNT(*) FROM approvals") == 0
    assert owner.one("SELECT COUNT(*) FROM questions") == 0


def test_an_ordinary_new_version_still_leads_on_from_the_old_link(app, owner):
    first = owner.extra(owner.project())
    old = owner.link(first)
    second = new_id(owner.ok(owner.post(f"/items/{first}/revise")))
    owner.ok(owner.post(f"/items/{second}/send"))
    assert owner.link(second) in Visitor(app, old).open().get_data(as_text=True)


def test_wrong_person_on_a_scope_confirmation(app, owner):
    project = owner.project()
    item = new_id(owner.ok(owner.post(f"/projects/{project}/scope")))
    link = owner.link(item)
    cut(owner, item)
    assert_gone(app, link)
    assert owner.link(item) != link
    assert Visitor(app, owner.link(item)).open().status_code == 200


def test_wrong_person_needs_a_sent_link_and_the_owner(app, owner):
    draft = owner.extra(owner.project(), do="draft")
    assert owner.post(f"/items/{draft}/wrong-person").status_code == 409
    assert app.test_client().post(f"/items/{draft}/wrong-person").status_code == 303


def test_a_cut_link_cannot_be_uncut_or_approved_in_the_database(app, owner):
    item = owner.extra(owner.project())
    cut(owner, item)
    with whole(app) as conn:
        for sql in ("DELETE FROM dead_links", "UPDATE dead_links SET link_hash='x'",
                    "INSERT OR REPLACE INTO dead_links SELECT * FROM dead_links"):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(sql)


def restore(app, make_app, backup):
    """The README's steps: the backup and the key in an empty folder, then `after-restore`."""
    old = app.config["DATA_DIR"]
    new = os.path.join(os.path.dirname(old), "restored")
    os.makedirs(new)
    shutil.copy(os.path.join(old, "link.key"), new)
    restored = make_app("restored")
    restore_res = restored.test_cli_runner().invoke(args=["restore", str(backup)])
    assert restore_res.exit_code == 0, restore_res.output
    result = restored.test_cli_runner().invoke(args=["after-restore"])
    assert result.exit_code == 0, result.output
    return restored, result.output


def test_a_restore_revives_nothing(app, owner, make_app):
    project = owner.project()
    done = approve_extra(owner, project, title="Old yes")
    done_link = owner.link(done)
    item = owner.extra(project)
    link = owner.link(item)
    held = Visitor(app, link).shown()
    cookie = owner.web.get_cookie("ws_session").value
    backup = backup_now(app.config)
    owner.ok(owner.post(f"/items/{item}/withdraw"))  # after the backup, so the restore forgets it
    restored, output = restore(app, make_app, backup)
    assert "Everyone is signed out" in output and "Affected workspaces: 1" in output
    assert "kite" not in output

    web = restored.test_client()
    web.set_cookie("ws_session", cookie)
    assert web.get("/settings").status_code == 303
    assert Visitor(restored, link).approve("Mallory", held).status_code == 410
    assert_gone(restored, link)
    assert Visitor(restored, done_link).open().status_code == 200  # a yes already given stays

    html = web.get("/login").get_data(as_text=True)
    csrf, nonce = csrf_in(html), nonce_in(html)
    cred = make_id_token(sub=owner.sub, email=owner.email, name=owner.name, nonce=nonce)
    response = web.post("/login", data={"csrf": csrf, "nonce": nonce, "credential": cred})
    assert response.status_code == 303
    home = text_of(web.get("/"))
    assert "Send these links again" in home and "One more landing page" in home
    assert "needs to be sent again" in text_of(web.get(f"/items/{item}"))


def test_admin_and_acting_session_cannot_answer_or_ask_on_client_link(make_app):
    app = make_app(ADMIN_EMAILS="admin@example.com")
    owner = Owner(app, login="owner", business="Kite Studio")
    item = owner.extra(owner.project(), title="Pooja unit", price="38500")
    link = owner.link(item)
    shown = Visitor(app, link).shown()

    admin = Owner(app, login="admin", business="Admin Desk", sub="sub-admin", email="admin@example.com")
    for path, data in (
        (f"{link}/approve", {"name": "Fake Client", "shown": shown}),
        (f"{link}/decline", {"reason": "no"}),
        (f"{link}/question", {"text": "who is this?"}),
    ):
        assert admin.web.post(path, data=data).status_code == 403

    entered = admin.post(f"/admin/owners/{owner.id}/enter")
    assert entered.status_code == 303
    assert "You can't answer for them from your own account." in text_of(admin.web.get(link))
    for path, data in (
        (f"{link}/approve", {"name": "Fake Client", "shown": shown}),
        (f"{link}/decline", {"reason": "no"}),
        (f"{link}/question", {"text": "who is this?"}),
    ):
        assert admin.web.post(path, data=data).status_code == 403

    assert owner.status(item) == "sent"
    assert owner.one("SELECT COUNT(*) FROM approvals") == 0
    assert owner.one("SELECT COUNT(*) FROM questions") == 0
    assert Visitor(app, link).approve("Neha Sharma", shown).status_code == 303
