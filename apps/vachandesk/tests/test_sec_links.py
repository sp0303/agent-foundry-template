"""Kara M4 and M5: cutting off a link for good, and what a restore must not bring back."""
import os
import re
import shutil
import sqlite3

import pytest

from app import db
from app.cli import backup_now
from conftest import Visitor, approve_extra, text_of, visit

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


def test_wrong_person_cuts_every_earlier_link_and_readies_a_new_one(app, owner):
    first = owner.extra(owner.project())
    old = owner.link(first)
    second = new_id(owner.ok(owner.post(f"/items/{first}/revise")))
    owner.ok(owner.post(f"/items/{second}/send"))
    middle = owner.link(second)
    held = Visitor(app, middle).shown()
    assert "This link reached the wrong person" in owner.text(f"/items/{second}")
    third = new_id(owner.ok(owner.post(f"/items/{second}/wrong-person")))
    assert owner.status(second) == "withdrawn" and owner.status(third) == "draft"
    for link in (old, middle):
        assert_gone(app, link)
    owner.ok(owner.post(f"/items/{third}/send"))
    fresh = owner.link(third)
    assert fresh not in (old, middle) and "Say yes" not in GONE
    assert visit(owner, third).approve().status_code == 303
    for link in (old, middle):
        assert_gone(app, link)  # they never follow on to the new one
    assert Visitor(app, middle).approve("Mallory", held).status_code == 410
    assert owner.one("SELECT COUNT(*) FROM approvals") == 1


def test_an_ordinary_new_version_still_leads_on_from_the_old_link(app, owner):
    first = owner.extra(owner.project())
    old = owner.link(first)
    second = new_id(owner.ok(owner.post(f"/items/{first}/revise")))
    owner.ok(owner.post(f"/items/{second}/send"))
    assert owner.link(second) in Visitor(app, old).open().get_data(as_text=True)


def test_wrong_person_on_an_approved_extra_keeps_the_record(app, owner):
    item = owner.extra(owner.project())
    link = owner.link(item)
    assert visit(owner, item).approve().status_code == 303
    owner.ok(owner.post(f"/items/{item}/wrong-person"))
    assert_gone(app, link)
    assert owner.status(item) == "approved" and owner.one("SELECT COUNT(*) FROM approvals") == 1
    assert owner.get(f"/items/{item}/share").status_code == 409


def test_wrong_person_on_a_scope_confirmation(app, owner):
    project = owner.project()
    item = new_id(owner.ok(owner.post(f"/projects/{project}/scope")))
    link = owner.link(item)
    owner.ok(owner.post(f"/items/{item}/wrong-person"))
    assert_gone(app, link)
    again = new_id(owner.ok(owner.post(f"/projects/{project}/scope")))
    assert again != item and owner.link(again) != link
    assert Visitor(app, owner.link(again)).open().status_code == 200


def test_wrong_person_needs_a_sent_link_and_the_owner(app, owner):
    draft = owner.extra(owner.project(), do="draft")
    assert owner.post(f"/items/{draft}/wrong-person").status_code == 409
    assert app.test_client().post(f"/items/{draft}/wrong-person").status_code == 303


def test_a_cut_link_cannot_be_uncut_or_approved_in_the_database(app, owner):
    item = owner.extra(owner.project())
    owner.ok(owner.post(f"/items/{item}/wrong-person"))
    conn = db.connect(db.path(app.config["DATA_DIR"]))
    for sql in ("DELETE FROM dead_links", "UPDATE dead_links SET item_id=999",
                "INSERT OR REPLACE INTO dead_links SELECT * FROM dead_links"):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql)
    conn.close()


def restore(app, make_app, backup):
    """The README's steps: the backup and the key in an empty folder, then `after-restore`."""
    old = app.config["DATA_DIR"]
    new = os.path.join(os.path.dirname(old), "restored")
    os.makedirs(new)
    shutil.copy(backup, os.path.join(new, "data.db"))
    shutil.copy(os.path.join(old, "link.key"), new)
    restored = make_app("restored")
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
    assert "kite" in output and "reset-owner" in output

    web = restored.test_client()
    web.set_cookie("ws_session", cookie)
    assert web.get("/settings").status_code == 303
    token = re.search(r'name="csrf" value="([^"]+)"', web.get("/login").get_data(as_text=True))[1]
    assert web.post("/login", data={"csrf": token, "login_name": "kite",
                                    "password": owner.password}).status_code == 400
    assert web.post("/recover", data={"csrf": token, "login_name": "kite", "code": owner.recovery,
                                      "password": "brand new pass"}).status_code == 400
    assert Visitor(restored, link).approve("Mallory", held).status_code == 410
    assert_gone(restored, link)
    assert Visitor(restored, done_link).open().status_code == 200  # a yes already given stays

    code = restored.test_cli_runner().invoke(args=["reset-owner", "kite"]).output.split(": ")[1]
    response = web.post("/recover", data={"csrf": token, "login_name": "kite",
                                          "code": code.strip(), "password": "brand new pass"})
    assert response.status_code == 200
    home = text_of(web.get("/"))
    assert "Send these links again" in home and "One more landing page" in home
    assert "needs to be sent again" in text_of(web.get(f"/items/{item}"))
