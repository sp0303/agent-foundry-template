"""An answer the owner says was not from their client (K16, task T-004)."""
import csv
import io
import re
import sqlite3
from pathlib import Path

import pytest

from app import db
from app.cli import initialise

from conftest import Owner, approve_extra, dump, race, text_of, visit, whole

APP = Path(__file__).resolve().parents[1] / "app"


def direct(owner, *statements):
    """SQL as a bug, or a person with the file, would run it: around the app."""
    with whole(owner.app, write=True) as conn:
        for sql, *params in statements:
            conn.execute(sql, params)


def confirmed_scope(owner):
    project = owner.project()
    response = owner.ok(owner.post(f"/projects/{project}/scope"))
    scope = int(response.location.split("/")[-2])
    assert visit(owner, scope).approve("A Stranger").status_code == 303
    return project, scope


def set_aside_by_sql(owner, item):
    direct(owner,
           ("INSERT INTO dead_links SELECT link_hash, id, workspace_id, 'wrong_person', 1 "
            "FROM items WHERE id=?", item),
           ("INSERT INTO set_asides SELECT id, workspace_id, 'not mine', 1 FROM items WHERE id=?",
            item))


COPY = ("INSERT INTO items(workspace_id, project_id, kind, status, title, price_paise, gst_mode, "
        "created_at) SELECT workspace_id, project_id, 'scope', 'draft', title, price_paise, "
        "gst_mode, 1 FROM items WHERE id=?")
SEND = ("UPDATE items SET status='sent', sent_at=1, expires_at=9999999999, valid_until='2027-01-01', "
        "link_nonce='n', link_hash=? WHERE id=?")


def test_two_live_scopes_are_still_impossible_by_direct_sql(owner):
    project, first = confirmed_scope(owner)
    direct(owner, (COPY, first))
    second = owner.one("SELECT MAX(id) FROM items")
    with pytest.raises(sqlite3.IntegrityError, match="cannot be replaced"):
        direct(owner, (SEND, "h2", second))
    with pytest.raises(sqlite3.IntegrityError, match="project is locked"):
        direct(owner, ("UPDATE projects SET agreed_paise=1 WHERE id=?", project))
    set_aside_by_sql(owner, first)
    direct(owner, ("UPDATE projects SET agreed_paise=1 WHERE id=?", project), (SEND, "h2", second),
           (COPY, first))
    third = owner.one("SELECT MAX(id) FROM items")
    with pytest.raises(sqlite3.IntegrityError, match="cannot be replaced"):
        direct(owner, (SEND, "h3", third))
    assert owner.one("SELECT status FROM items_now WHERE id=?", first) == "set_aside"


# ---- over HTTP -------------------------------------------------------------

def item_in(response):
    return int(re.search(r"/items/(\d+)", response.location).group(1))


def set_aside(owner, item, reason="The link was forwarded to Ravi"):
    return owner.post(f"/items/{item}/set-aside", {"reason": reason})


def send_again(owner, item):
    return item_in(owner.ok(owner.post(f"/items/{item}/send-again")))


def rows_of(owner):
    text = owner.get("/unbilled.csv").get_data().decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


def answered(owner, title="Landing page", price="4000", name="Ravi Stranger", **kw):
    project = owner.project(**kw)
    item = owner.extra(project, title, price)
    assert visit(owner, item).approve(name).status_code == 303
    return project, item


def rows_in(owner, table, item):
    column = "id" if table == "items" else "item_id"
    with whole(owner.app) as conn:
        return [tuple(r) for r in conn.execute(f"SELECT * FROM {table} WHERE {column}=?", (item,))]


def test_w1_it_leaves_every_figure(owner):
    client = owner.client()
    project = owner.project(client_id=client, delivery_date="2026-07-10")
    bad = owner.extra(project, "Forwarded page", "4000", extra_days="3")
    assert visit(owner, bad).approve("Ravi Stranger").status_code == 303
    approve_extra(owner, project, title="Real one", price="2500")
    free = owner.extra(project, "Free favour", "900", no_charge="1")
    assert visit(owner, free).approve().status_code == 303
    third = owner.extra(project, "Another", "100")
    owner.ok(set_aside(owner, bad))
    owner.ok(set_aside(owner, free))
    for path in ("/", f"/projects/{project}", f"/clients/{client}", f"/projects/{project}/statement"):
        assert "₹52,500" in owner.text(path), path
    assert "₹52,500" in visit(owner, third).text()
    assert "₹2,500 to bill" in owner.text("/clients")
    page = owner.text(f"/projects/{project}")
    assert "Not billed yet: ₹2,500" in page and "Goodwill given away" not in page
    assert "Delivery 10 July" in page and "13 July" not in page
    assert [r["Extra"] for r in rows_of(owner)] == ["Real one"]


def test_w2_the_record_is_untouched_and_the_mark_is_fixed(owner):
    _project, item = answered(owner)
    open_item = owner.extra(owner.project(title="Other"))
    before = rows_in(owner, "items", item), rows_in(owner, "approvals", item)
    owner.ok(set_aside(owner, item))
    assert (rows_in(owner, "items", item), rows_in(owner, "approvals", item)) == before
    live = owner.extra(owner.project(title="Third"))
    assert visit(owner, live).approve().status_code == 303
    insert = ("INSERT INTO set_asides SELECT id, workspace_id, 'x', 1 FROM items WHERE id=?",)
    for statement, value in (
            ("UPDATE set_asides SET reason='y' WHERE item_id=?", item),
            ("DELETE FROM set_asides WHERE item_id=?", item),
            ("INSERT OR REPLACE INTO set_asides SELECT item_id, workspace_id, 'y', 2 "
             "FROM set_asides WHERE item_id=?", item),
            (insert[0], open_item),
            (insert[0], live),
            ("INSERT INTO fresh_links SELECT 'h', 'n', id, workspace_id, 1 FROM items WHERE id=?",
             item)):
        with pytest.raises(sqlite3.IntegrityError):
            direct(owner, (statement, value))
    assert owner.one("SELECT COUNT(*) FROM set_asides") == 1


@pytest.mark.parametrize("changed", [False, True])
def test_w3_the_client_is_told_on_the_next_versions(owner, changed, fake_clock):
    _project, item = answered(owner)
    fake_clock.forward(days=2)
    owner.ok(set_aside(owner, item))
    if changed:
        new = item_in(owner.ok(owner.post(f"/items/{item}/revise")))
        owner.ok(owner.post(f"/items/{new}/edit", {
            "title": "Landing page", "price": "4500", "extra_days": "0",
            "valid_until": "2026-06-29", "do": "send"}))
        assert "I've updated" in owner.text(f"/items/{new}/share")
    else:
        new = send_again(owner, item)
        sheet = owner.text(f"/items/{new}/share")
        assert "adding this up" in sheet and "I've updated" not in sheet
        assert send_again(owner, item) == new  # pressed twice
    lines = ("About an earlier answer", "A yes to ₹4,000, given on 20 June 2026, has been set aside.",
             "Kite Studio says it wasn't from you.")
    page = visit(owner, new).text()
    assert all(line in page for line in lines)
    assert "Ravi" not in page and "forwarded" not in page
    owner.ok(owner.post(f"/items/{new}/withdraw"))
    third = item_in(owner.ok(owner.post(f"/items/{new}/revise")))
    owner.ok(owner.post(f"/items/{third}/send"))
    client = visit(owner, third)
    assert all(line in client.text() for line in lines)
    assert client.approve("Neha Sharma").status_code == 303
    assert "Before you answered, an earlier yes to ₹4,000, given on 20 June 2026" in client.text()
    assert "set_aside" in owner.one("SELECT shown_json FROM approvals WHERE item_id=?", third)
    total = "₹54,500" if changed else "₹54,000"
    assert total in owner.text("/")


def test_a_page_with_no_set_aside_answer_keeps_its_old_shape(owner):
    _project, item = answered(owner)
    assert "set_aside" not in owner.one("SELECT shown_json FROM approvals WHERE item_id=?", item)


def test_w4_every_old_link_says_why_and_takes_nothing(owner, fake_clock):
    project = owner.project()
    first = owner.extra(project, "Secret page", "4000")
    old = visit(owner, first)
    second = item_in(owner.ok(owner.post(f"/items/{first}/revise")))
    owner.ok(owner.post(f"/items/{second}/send"))
    client = visit(owner, second)
    assert client.approve("Ravi Stranger").status_code == 303
    fake_clock.forward(days=1)
    owner.ok(set_aside(owner, second))
    before = dump(owner.app, owner.id)
    for visitor in (old, client):
        for response in (visitor.open(), visitor.web.post(visitor.link + "/approve", data={}),
                         visitor.decline(), visitor.ask("hi")):
            page = text_of(response)
            assert response.status_code == 410
            assert "An answer about this was set aside on 21 June 2026." in page
            for secret in ("Secret page", "4,000", "Ravi", "Kite", "forwarded"):
                assert secret not in page
        assert visitor.web.head(visitor.link).status_code == 410
    assert dump(owner.app, owner.id) == before


def test_w4_an_answer_in_flight_is_refused(owner):
    project = owner.project()
    first = owner.extra(project)
    assert visit(owner, first).decline("no").status_code == 303
    second = item_in(owner.ok(owner.post(f"/items/{first}/revise")))
    owner.ok(owner.post(f"/items/{second}/send"))
    client = visit(owner, second)
    shown = client.shown()
    results = race(owner.app, lambda: set_aside(owner, first),
                   lambda: client.approve(shown=shown))
    assert {r.status_code for r in results} <= {303, 410}
    if results[1].status_code == 410:
        assert owner.status(second) == "sent"
    # Either way the newer version has a fresh link and the old one is dead.
    assert client.open().status_code == 410
    assert visit(owner, second).open().status_code == 200


def test_a_newer_version_gets_a_fresh_link_and_its_send_sheet(owner):
    project = owner.project()
    first = owner.extra(project)
    assert visit(owner, first).decline("no").status_code == 303
    second = item_in(owner.ok(owner.post(f"/items/{first}/revise")))
    owner.ok(owner.post(f"/items/{second}/send"))
    stale = visit(owner, second)
    response = owner.ok(set_aside(owner, first))
    assert response.location.endswith(f"/items/{second}/share")
    assert "Set aside. The old links no longer work." in owner.text(response.location)
    assert stale.open().status_code == 410
    assert "A no to ₹4,000" in visit(owner, second).text()


def test_w5_the_statement_lists_it_until_a_later_answer_stands(owner):
    project, item = answered(owner)
    owner.ok(set_aside(owner, item))
    path = f"/projects/{project}/statement"
    page = owner.text(path)
    assert "Answers set aside by Kite Studio, not counted" in page
    assert "Landing page" in page and "Said yes" in page and "₹4,000" in page
    assert "Approved by" not in page and "Ravi" not in page and "forwarded" not in page
    new = send_again(owner, item)
    assert "Answers set aside" in owner.text(path)
    assert visit(owner, new).approve("Neha Sharma").status_code == 303
    page = owner.text(path)
    assert "Answers set aside" not in page and "₹54,000" in page


WARNING = "You billed ₹4,000 for this, and that answer was set aside"


def test_w6_billed_money_stays_in_sight_until_undone(owner):
    project, item = answered(owner)
    owner.ok(owner.post(f"/items/{item}/billed"))
    owner.ok(set_aside(owner, item))
    for path in (f"/items/{item}", f"/projects/{project}", "/"):
        assert WARNING in owner.text(path), path
    [row] = rows_of(owner)
    assert row["Billing note"] == WARNING and row["Amount (INR)"] == "0.00"
    assert row["Confirmation"] == "Answer set aside" and row["Approved by"] == ""
    assert "Not billed yet: ₹0" in owner.text(f"/projects/{project}")
    assert " Billed " not in owner.text(f"/items/{item}").split("Timeline")[0]
    new = send_again(owner, item)
    later = "You already billed ₹4,000 for this, on an answer that was set aside."
    assert later in owner.text(f"/items/{new}")
    assert f"/items/{item}/unbilled" in owner.get(f"/items/{new}").get_data(as_text=True)
    page = text_of(owner.undo(item, follow_redirects=True))
    assert "Billing undone. Nothing is owed for this, because the answer was set aside." in page
    assert "Put back in the unbilled list" not in page
    assert later not in owner.text(f"/items/{new}") and rows_of(owner) == []


def noted_confirmed(owner, price):
    project = owner.project()
    note = owner.noted(project)
    owner.ok(owner.post(f"/items/{note}/billed"))
    ask = item_in(owner.ok(owner.post(f"/items/{note}/confirm")))
    owner.ok(owner.post(f"/items/{ask}/edit", {
        "title": "Logo tweak", "price": price, "extra_days": "0",
        "valid_until": "2026-06-27", "do": "send"}))
    assert visit(owner, ask).approve("Ravi Stranger").status_code == 303
    return project, note, ask


def test_w6_only_what_went_on_top_of_a_billed_note_is_warned_about(owner):
    project, note, ask = noted_confirmed(owner, "2500")
    owner.ok(owner.post(f"/items/{ask}/billed"))
    owner.ok(set_aside(owner, ask))
    words = "You billed ₹500 for this, and that answer was set aside"
    for path in (f"/items/{note}", f"/items/{ask}", f"/projects/{project}", "/"):
        assert words in owner.text(path), path
    assert "True total ₹52,000" in owner.text(f"/projects/{project}")
    page = text_of(owner.undo(ask, follow_redirects=True))
    assert "Put back in the unbilled list" not in page and words not in page
    assert owner.one("SELECT item_id FROM billings") == note


def test_a_confirmation_billed_first_leaves_the_note_owed_and_says_so(owner):
    project = owner.project()
    note = owner.noted(project)
    ask = item_in(owner.ok(owner.post(f"/items/{note}/confirm")))
    owner.ok(owner.post(f"/items/{ask}/send"))
    assert visit(owner, ask).approve().status_code == 303
    owner.ok(owner.post(f"/items/{ask}/billed"))
    owner.ok(set_aside(owner, ask))
    assert "You billed ₹2,000 for this, and that answer was set aside" in owner.text(f"/items/{note}")
    page = text_of(owner.undo(ask, follow_redirects=True))
    assert "Billing undone. What you noted is back in the unbilled list." in page


def test_w7_a_no_on_a_noted_extra(owner):
    project = owner.project()
    note = owner.noted(project)
    owner.ok(owner.post(f"/items/{note}/billed"))
    ask = item_in(owner.ok(owner.post(f"/items/{note}/confirm")))
    owner.ok(owner.post(f"/items/{ask}/send"))
    assert visit(owner, ask).decline("not mine").status_code == 303
    said_no = "and the client said no"
    assert said_no in owner.text("/")
    owner.ok(set_aside(owner, ask))
    for path in (f"/items/{note}", f"/items/{ask}", f"/projects/{project}", "/"):
        assert said_no not in owner.text(path), path
    assert "True total ₹52,000" in owner.text(f"/projects/{project}")
    page = owner.text(f"/items/{ask}")
    assert "Said no on" in page and "not mine" in page
    assert "What you noted counts again." in owner.text(f"/items/{note}")


def test_w8_the_scope_unlocks_and_can_be_confirmed_again(owner):
    project, scope = confirmed_scope(owner)
    owner.ok(set_aside(owner, scope))
    assert "Change it first" in owner.text(f"/items/{scope}")
    assert "Locked now" not in owner.text(f"/projects/{project}")
    new = int(owner.ok(owner.post(f"/projects/{project}/scope")).location.split("/")[-2])
    assert new != scope and "About an earlier answer" in visit(owner, new).text()
    assert visit(owner, new).approve("Neha Sharma").status_code == 303
    assert "Locked now" in owner.text(f"/projects/{project}")


def test_w8_another_yes_keeps_the_project_locked(owner):
    project, scope = confirmed_scope(owner)
    approve_extra(owner, project)
    owner.ok(set_aside(owner, scope))
    assert "Locked now" in owner.text(f"/projects/{project}")
    assert "Change it first" not in owner.text(f"/items/{scope}")


def test_w9_refusals_change_nothing(owner, app):
    project, item = answered(owner)
    open_item = owner.extra(project)
    draft = owner.extra(project, do="draft")
    note = owner.noted(project)
    withdrawn = owner.extra(project)
    owner.ok(owner.post(f"/items/{withdrawn}/withdraw"))
    stranger = Owner(app, login="other", business="Other Co")
    before = dump(app, owner.id)
    response = set_aside(owner, item, "   ")
    assert response.status_code == 400 and "Write a short reason first." in text_of(response)
    assert re.search(r'<details class="confirm" open>', response.get_data(as_text=True))
    assert set_aside(owner, item, "x" * 501).status_code == 400
    for other in (open_item, draft, note, withdrawn):
        assert set_aside(owner, other).status_code == 409
        assert owner.post(f"/items/{other}/send-again").status_code == 409
    assert set_aside(stranger, item).status_code == 404
    assert stranger.post(f"/items/{item}/send-again").status_code == 404
    assert owner.web.post(f"/items/{item}/set-aside", data={"reason": "x"}).status_code == 400
    assert dump(app, owner.id) == before


def test_w9_twice_at_once_and_against_revise(owner, app):
    _project, item = answered(owner)
    token = owner.csrf()

    def press(reason):
        return owner.web.post(f"/items/{item}/set-aside", data={"csrf": token, "reason": reason})

    results = race(app, lambda: press("first"), lambda: press("second"))
    assert [r.status_code for r in results] == [303, 303]
    assert owner.one("SELECT COUNT(*) FROM set_asides") == 1
    kept = owner.one("SELECT reason FROM set_asides")
    owner.ok(set_aside(owner, item, "third"))
    assert owner.one("SELECT reason FROM set_asides") == kept

    other = owner.extra(owner.project(title="Two"))
    assert visit(owner, other).decline("no").status_code == 303
    token = owner.csrf()
    race(app, lambda: owner.web.post(f"/items/{other}/set-aside",
                                     data={"csrf": token, "reason": "r"}),
         lambda: owner.web.post(f"/items/{other}/revise", data={"csrf": token}))
    assert owner.one("SELECT COUNT(*) FROM set_asides WHERE item_id=?", other) == 1
    assert owner.one("SELECT COUNT(*) FROM items WHERE replaces_id=?", other) == 1


def test_the_wrong_person_button_stops_at_a_set_aside_answer(owner):
    _project, item = answered(owner)
    assert "The answer still counts." in owner.text(f"/items/{item}")
    owner.ok(set_aside(owner, item))
    page = owner.text(f"/items/{item}")
    assert "reached the wrong person" not in page
    assert "SET ASIDE" in page and "PAKKA" not in page
    assert "Said yes: Ravi Stranger" in page and "forwarded to Ravi" in page
    assert "Set aside: Landing page" in page and "Approved: Landing page" in page
    assert owner.post(f"/items/{item}/wrong-person").status_code == 409
    closed = owner.text("/")
    assert "Recently closed" in closed and "Send it again" in closed


def test_send_again_stops_at_a_newer_draft_and_a_removed_note(owner):
    _project, item = answered(owner)
    owner.ok(set_aside(owner, item))
    owner.ok(owner.post(f"/items/{item}/revise"))
    assert owner.post(f"/items/{item}/send-again").status_code == 409
    project, note, ask = noted_confirmed(owner, "2000")
    owner.ok(set_aside(owner, ask))
    owner.ok(owner.undo(note))
    owner.ok(owner.post(f"/items/{note}/remove"))
    assert owner.post(f"/items/{ask}/send-again").status_code == 409
    assert owner.post(f"/items/{ask}/revise").status_code == 409
    assert "Ask again?" not in owner.text(f"/items/{ask}")


def test_w10_fresh_links_run_out_but_cutting_never_does(owner):
    project = owner.project()
    item = owner.extra(project)
    seen = [visit(owner, item)]
    for _ in range(20):
        owner.ok(owner.post(f"/items/{item}/wrong-person"))
        seen.append(visit(owner, item))
    assert [v.open().status_code for v in seen] == [410] * 20 + [200]
    for _ in range(5):
        response = owner.ok(owner.post(f"/items/{item}/wrong-person"))
    assert response.location.endswith(f"/items/{item}")
    assert owner.one("SELECT COUNT(*) FROM fresh_links") == 20
    assert owner.one("SELECT COUNT(*) FROM dead_links") == 21
    assert seen[-1].open().status_code == 410
    assert owner.status(item) == "withdrawn"  # nothing open is left on a dead link
    page = owner.text(f"/items/{item}")
    assert "No more fresh links for this one." in page and "Make a new version" in page
    new = item_in(owner.ok(owner.post(f"/items/{item}/revise")))
    owner.ok(owner.post(f"/items/{new}/send"))
    assert visit(owner, new).open().status_code == 200


def test_reads_of_items_go_through_the_view():
    raw = [p.name for p in sorted(APP.rglob("*.py"))
           if p.name not in ("cli.py", "links.py")
           and re.search(r"\b(FROM|JOIN)\s+items\b", p.read_text())]
    assert raw == []


@pytest.mark.parametrize("old_version", [1, 2, 3])
def test_w11_a_filled_first_version_database_is_brought_up(make_app, old_version):
    app = make_app()
    owner = Owner(app)
    project, item = answered(owner)
    owner.ok(owner.post(f"/items/{item}/billed"))
    owner.noted(project)
    confirmed_scope(owner)
    tables = ("workspaces", "clients", "projects", "items", "approvals", "billings")

    def everything():
        with whole(app) as conn:
            return {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY 1")] for t in tables}

    before = everything()
    mdb = db.mongo(app.config)
    update = {"$set": {"schema": old_version}}
    if old_version == 1:
        update["$unset"] = {"tables.set_asides": ""}
    mdb.workspaces.update_many({}, update)
    mdb.meta.update_one({"_id": "schema"}, {"$set": {"version": old_version}})
    initialise(app.config)
    backups = list(Path(app.config["DATA_DIR"], "backups").glob("before-migration-*.jsonl.gz"))
    assert len(backups) == 1
    assert db.version(mdb) == db.latest_version()
    assert mdb.workspaces.find_one({"_id": owner.id})["schema"] == db.latest_version()
    assert everything() == before
    assert "₹56,000" in owner.text(f"/projects/{project}")
    owner.ok(set_aside(owner, item))
    with whole(app, write=True) as conn:
        conn.execute("DELETE FROM workspaces WHERE id=?", (owner.id,))
    with whole(app) as conn:
        for table in (*tables, "set_asides", "dead_links", "fresh_links"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table


@pytest.mark.parametrize("old_version", [1, 2, 3])
def test_w11_old_login_name_doc_upgrades_to_google_sub(make_app, old_version):
    app = make_app()
    owner = Owner(app)
    project, item = answered(owner)
    wid = owner.id  # looked up by Google account, which this test changes
    mdb = db.mongo(app.config)
    doc = mdb.workspaces.find_one({"_id": wid})
    ws = dict(doc["tables"]["workspaces"][0])
    old_name = "legacy-kite"
    ws["login_name"] = old_name
    ws["password_hash"] = "old-pw-hash"
    ws["recovery_hash"] = "old-rec-hash"
    ws.pop("google_sub", None)
    ws.pop("email", None)
    ws.pop("owner_name", None)
    doc["schema"] = old_version
    doc["tables"]["workspaces"] = [ws]
    if old_version == 1:
        doc["tables"].pop("set_asides", None)
    mdb.workspaces.replace_one({"_id": wid}, doc)
    mdb.meta.update_one({"_id": "schema"}, {"$set": {"version": old_version}})
    initialise(app.config)
    upgraded = mdb.workspaces.find_one({"_id": wid})
    assert upgraded["schema"] == db.latest_version()
    assert upgraded["google_sub"] == old_name
    ws_after = upgraded["tables"]["workspaces"][0]
    assert ws_after["google_sub"] == old_name
    assert "login_name" not in ws_after
    assert "password_hash" not in ws_after
    assert "recovery_hash" not in ws_after
    assert len(upgraded["tables"]["projects"]) == 1
    assert len(upgraded["tables"]["items"]) == 1
    assert len(upgraded["tables"]["approvals"]) == 1


@pytest.mark.parametrize("answer", ["approved", "declined"])
@pytest.mark.parametrize("free", [False, True])
def test_once_answered_the_notice_is_quiet_and_past(owner, answer, free):
    project = owner.project()
    item = owner.extra(project, no_charge="1" if free else "")
    assert visit(owner, item).approve("Ravi Stranger").status_code == 303
    owner.ok(set_aside(owner, item))
    client = visit(owner, send_again(owner, item))
    assert "please talk to them before you answer" in client.text()
    assert (client.approve() if answer == "approved" else client.decline()).status_code == 303
    record = owner.one("SELECT shown_json FROM approvals WHERE item_id<>?", item)
    page = client.text()
    what = "at no charge" if free else "to ₹4,000"
    assert (f"About an earlier answer Before you answered, an earlier yes {what}, given on 20 June "
            "2026, had been set aside. Kite Studio said it wasn't from you.") in page
    assert "talk to them before" not in page and "has been set aside" not in page
    assert "banner--wait" not in client.open().get_data(as_text=True)
    assert record == owner.one("SELECT shown_json FROM approvals WHERE item_id<>?", item)


def test_the_set_aside_page_labels_its_totals_as_sent(owner):
    _project, item = answered(owner)
    assert "As it was sent" not in owner.text(f"/items/{item}")
    owner.ok(set_aside(owner, item))
    page = owner.text(f"/items/{item}")
    assert "As it was sent Total before ₹50,000 This extra + ₹4,000 New total ₹54,000" in page


def test_v2_old_link_does_not_say_set_aside_when_its_own_answer_stands(owner):
    project = owner.project()
    v1 = owner.extra(project, "Landing page", "4000")
    v1_link = visit(owner, v1)
    assert v1_link.decline("no").status_code == 303
    v2 = item_in(owner.ok(owner.post(f"/items/{v1}/revise")))
    owner.ok(owner.post(f"/items/{v2}/send"))
    v2_old = visit(owner, v2)
    assert v2_old.approve("Neha Sharma").status_code == 303
    owner.ok(set_aside(owner, v1))
    v2_resp = v2_old.open()
    assert v2_resp.status_code == 410
    assert "was set aside" not in text_of(v2_resp)
    v1_resp = v1_link.open()
    assert v1_resp.status_code == 410
    assert "was set aside" in text_of(v1_resp)


def test_dead_link_cut_time_controls_set_aside_notice(owner, fake_clock):
    project = owner.project()
    v1 = owner.extra(project, "Landing page", "4000")
    v1_cut_before = visit(owner, v1)
    owner.ok(owner.post(f"/items/{v1}/wrong-person"))
    assert visit(owner, v1).approve("Ravi Stranger").status_code == 303
    fake_clock.forward(days=1)
    owner.ok(set_aside(owner, v1))
    before_resp = v1_cut_before.open()
    assert before_resp.status_code == 410
    assert "was set aside" in text_of(before_resp)

    v2 = send_again(owner, v1)
    v2_cut_after = visit(owner, v2)
    fake_clock.forward(days=1)
    owner.ok(owner.post(f"/items/{v2}/wrong-person"))
    after_resp = v2_cut_after.open()
    assert after_resp.status_code == 410
    assert "was set aside" not in text_of(after_resp)
    assert "This link no longer works." in text_of(after_resp)


def test_two_set_aside_answers_are_listed_oldest_first(owner, fake_clock):
    project = owner.project()
    v1 = owner.extra(project, "Landing page", "4000")
    assert visit(owner, v1).approve("Ravi Stranger").status_code == 303
    fake_clock.forward(days=1)
    owner.ok(set_aside(owner, v1))
    v2 = item_in(owner.ok(owner.post(f"/items/{v1}/revise")))
    owner.ok(owner.post(f"/items/{v2}/edit", {
        "title": "Landing page", "price": "2500", "extra_days": "0",
        "valid_until": "2026-06-29", "do": "send"}))
    assert visit(owner, v2).approve("Other Stranger").status_code == 303
    fake_clock.forward(days=1)
    owner.ok(set_aside(owner, v2))
    v3 = send_again(owner, v2)
    page = visit(owner, v3).text()
    first = page.find("A yes to ₹4,000, given on 20 June 2026, has been set aside.")
    second = page.find("A yes to ₹2,500, given on 21 June 2026, has been set aside.")
    assert 0 <= first < second


def test_statement_keeps_set_aside_yes_after_later_no_until_later_yes(owner):
    project, v1 = answered(owner)
    owner.ok(set_aside(owner, v1))
    v2 = send_again(owner, v1)
    assert visit(owner, v2).decline("not yet").status_code == 303
    path = f"/projects/{project}/statement"
    page = owner.text(path)
    assert "Answers set aside by Kite Studio, not counted" in page
    assert "Landing page" in page and "Said yes" in page and "₹4,000" in page
    v3 = item_in(owner.ok(owner.post(f"/items/{v2}/revise")))
    owner.ok(owner.post(f"/items/{v3}/send"))
    assert visit(owner, v3).approve("Neha Sharma").status_code == 303
    page = owner.text(path)
    assert "Answers set aside" not in page and "₹54,000" in page


@pytest.mark.parametrize("bad", ["\u200b", "\u3164", "\u2800", "\ufe0f"])
def test_invisible_reason_is_refused(owner, bad):
    _project, item = answered(owner)
    response = set_aside(owner, item, bad)
    assert response.status_code == 400
    assert owner.one("SELECT COUNT(*) FROM set_asides") == 0
    assert owner.one("SELECT status FROM items_now WHERE id=?", item) == "approved"


def test_hindi_reason_is_accepted(owner):
    _project, item = answered(owner)
    owner.ok(set_aside(owner, item, "गलत व्यक्ति"))
    assert owner.one("SELECT reason FROM set_asides WHERE item_id=?", item) == "गलत व्यक्ति"


def test_unassigned_emoji_reason_is_accepted(owner):
    _project, item = answered(owner)
    owner.ok(set_aside(owner, item, "\U0001fae9"))
    assert owner.one("SELECT reason FROM set_asides WHERE item_id=?", item) == "\U0001fae9"


def test_home_with_held_note_and_set_aside_bill_is_not_all_billed_or_quiet(owner):
    project = owner.project()
    note = owner.noted(project)
    ask = item_in(owner.ok(owner.post(f"/items/{note}/confirm")))
    owner.ok(owner.post(f"/items/{ask}/send"))
    assert visit(owner, ask).approve("Ravi Stranger").status_code == 303
    owner.ok(owner.post(f"/items/{ask}/billed"))
    owner.ok(set_aside(owner, ask))
    home = owner.text("/")
    assert "Check these bills" in home
    assert "Nothing to bill now. Check the bills below." in home
    assert "All billed. Nice." not in home
    assert "Nothing to do on these" not in home


def test_home_with_overbilled_confirmation_is_not_all_billed_or_quiet(owner):
    noted_confirmed(owner, "1500")
    home = owner.text("/")
    assert "Check these bills" in home
    assert "Nothing to bill now. Check the bills below." in home
    assert "All billed. Nice." not in home
    assert "Nothing to do on these" not in home
    assert "You billed ₹500 more than agreed" in home


def test_fully_billed_set_aside_reapproved_shows_as_billed_block(owner):
    project = owner.project()
    v1 = owner.extra(project, "Landing page", "2000")
    assert visit(owner, v1).approve("Ravi Stranger").status_code == 303
    owner.ok(owner.post(f"/items/{v1}/billed"))
    owner.ok(set_aside(owner, v1))
    v2 = send_again(owner, v1)
    assert visit(owner, v2).approve("Neha Sharma").status_code == 303
    owner.extra(project, "Waiting extra", "1000")

    def blocks_of(html):
        return [(cls, text_of(body)) for cls, body in
                re.findall(r'<li class="block ([^"]+)">(.*?)</li>', html, re.S)]

    home_html = owner.get("/").get_data(as_text=True)
    home_text = text_of(home_html)
    assert "Now ₹52,000" in home_text
    home_blocks = [cls for cls, body in blocks_of(home_html) if "Landing page" in body]
    assert len(home_blocks) == 1 and "block--billed" in home_blocks[0]
    assert "block--yes" not in home_blocks[0]

    proj_html = owner.get(f"/projects/{project}").get_data(as_text=True)
    proj_text = text_of(proj_html)
    assert "True total ₹52,000" in proj_text
    assert "Not billed yet: ₹0" in proj_text
    proj_blocks = [cls for cls, body in blocks_of(proj_html) if "Landing page" in body]
    assert len(proj_blocks) == 1 and "block--billed" in proj_blocks[0]
    assert "block--yes" not in proj_blocks[0]
    assert "Undo billed" in proj_text
