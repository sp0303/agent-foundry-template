"""Review findings: the database guards against replace and renumbering, and no double billing."""
import csv
import io
import sqlite3

import pytest

from conftest import Owner, dump, text_of, visit, whole


@pytest.fixture
def stored(owner):
    """An approved, a sent, a noted and a draft item; nothing hangs off the sent and noted ones."""
    project = owner.project()
    approved = owner.extra(project, form_key="k-approved")
    client = visit(owner, approved)
    client.ask("Why?")
    client.approve()
    sent = owner.extra(project, title="Waiting one", form_key="k-sent")
    note = owner.noted(project, form_key="k-note")
    draft = owner.extra(project, title="Draft", do="draft", form_key="k-draft")
    other = Owner(owner.app, login="other", business="Other Works")
    return {"owner": owner, "other": other, "approved": approved, "sent": sent, "note": note,
            "draft": draft, "mine": owner.id, "theirs": other.id}


COLUMNS = "google_sub,created_at"
ITEM = ("id,workspace_id,project_id,kind,status,form_key,title,price_paise,gst_mode,created_at")

ATTACKS = [
    f"INSERT OR REPLACE INTO workspaces(id,{COLUMNS}) SELECT id,{COLUMNS} FROM workspaces WHERE id={{mine}}",
    f"REPLACE INTO workspaces({COLUMNS}) SELECT {COLUMNS} FROM workspaces WHERE id={{mine}}",
    "UPDATE OR REPLACE workspaces SET google_sub='sub-kite' WHERE id={theirs}",
    "UPDATE OR REPLACE workspaces SET id={mine} WHERE id={theirs}",
    "UPDATE OR REPLACE workspaces SET rowid={mine} WHERE id={theirs}",
    "UPDATE workspaces SET id=999 WHERE id={mine}",
    "UPDATE workspaces SET rowid=999 WHERE id={mine}",
    "UPDATE items SET id=999 WHERE id={sent}",
    "UPDATE items SET rowid=999 WHERE id={sent}",
    "UPDATE items SET _rowid_=999 WHERE id={sent}",
    "UPDATE items SET rowid=999 WHERE id={note}",
    "UPDATE items SET oid=999 WHERE id={approved}",
    "UPDATE OR REPLACE items SET rowid={sent} WHERE id={draft}",
    "UPDATE OR REPLACE items SET form_key='k-sent' WHERE id={draft}",
    f"INSERT OR REPLACE INTO items({ITEM}) SELECT {ITEM.replace('id,w', '999,w', 1).replace('status', chr(39) + 'draft' + chr(39))} "
    "FROM items WHERE id={sent}",
    f"INSERT OR REPLACE INTO items({ITEM}) SELECT {ITEM.replace('status', chr(39) + 'draft' + chr(39)).replace('form_key', 'NULL')} "
    "FROM items WHERE id={sent}",
    "INSERT OR REPLACE INTO questions SELECT id,workspace_id,item_id,'changed',asked_at,reply,replied_at FROM questions",
]


@pytest.mark.parametrize("recursive", [True, False])
@pytest.mark.parametrize("sql", ATTACKS)
def test_replace_and_renumber_are_refused(stored, sql, recursive):
    app = stored["owner"].app
    before = dump(app, stored["mine"]), dump(app, stored["theirs"])
    with whole(app) as conn:
        if not recursive:
            conn.execute("PRAGMA recursive_triggers=OFF")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql.format(**{k: v for k, v in stored.items() if isinstance(v, int)}))
    assert (dump(app, stored["mine"]), dump(app, stored["theirs"])) == before


def test_the_whole_workspace_can_still_be_deleted(stored):
    app = stored["owner"].app
    with whole(app, write=True) as conn:
        conn.execute("PRAGMA recursive_triggers=OFF")
        conn.execute("DELETE FROM workspaces WHERE id=?", (stored["mine"],))
    assert all(rows == [] for rows in dump(app, stored["mine"]).values())
    assert dump(app, stored["theirs"])["workspaces"]


def test_taken_google_sub_cannot_create_a_second_workspace(owner):
    from app import db
    from conftest import csrf_in, make_id_token, nonce_in

    assert db.create_workspace(
        {"google_sub": owner.sub, "email": "other@example.com", "owner_name": "Dup", "created_at": 1},
        database=db.mongo(owner.app.config),
    ) is None
    web = owner.app.test_client()
    html = web.get("/login").get_data(as_text=True)
    csrf, nonce = csrf_in(html), nonce_in(html)
    cred = make_id_token(sub=owner.sub, email=owner.email, name=owner.name, nonce=nonce)
    response = web.post("/login", data={"csrf": csrf, "nonce": nonce, "credential": cred})
    assert response.status_code == 303
    assert owner.one("SELECT COUNT(*) FROM workspaces") == 1
    assert db.by_sub(owner.sub, database=db.mongo(owner.app.config))["id"] == owner.id


# ---- a billed note that the client then confirms -----------------------------------

def confirmed(owner, price, billed=True, bill_late=False, revise=False):
    project = owner.project()
    note = owner.noted(project, title="Logo tweak", price="2000")
    if billed and not bill_late:
        owner.ok(owner.post(f"/items/{note}/billed"))
    response = owner.ok(owner.post(f"/items/{note}/confirm"))
    ask = int(response.location.rsplit("/", 1)[1])
    fields = {"title": "Logo tweak", "price": price, "do": "send"}
    owner.ok(owner.post(f"/items/{ask}/edit", fields))
    if bill_late:
        owner.ok(owner.post(f"/items/{note}/billed"))
    if revise:
        response = owner.ok(owner.post(f"/items/{ask}/revise"))
        ask = int(response.location.split("/items/")[1].split("/")[0])
        owner.ok(owner.post(f"/items/{ask}/edit", fields))
    assert visit(owner, ask).approve().status_code == 303
    return project, ask


def csv_rows(owner):
    body = owner.get("/unbilled.csv").data.decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(body)))


@pytest.mark.parametrize("late,revise", [(False, False), (True, False), (False, True)])
def test_dearer_confirmation_bills_only_the_difference(owner, late, revise):
    project, ask = confirmed(owner, "3000", bill_late=late, revise=revise)
    words = "₹2,000 of this is already billed"
    home, page, item = owner.text("/"), owner.text(f"/projects/{project}"), owner.text(f"/items/{ask}")
    assert "₹1,000 approved, not billed yet" in home and words in home
    assert "Not billed yet: ₹1,000" in page and words in page and words in item
    assert "₹1,000 to bill" in owner.text("/clients")
    [row] = csv_rows(owner)
    assert row["Amount (INR)"] == "1000.00" and row["Billing note"] == words
    owner.ok(owner.post(f"/items/{ask}/billed"))
    assert "All billed" in owner.text("/") and csv_rows(owner) == []
    owner.ok(owner.undo(ask))
    assert "Not billed yet: ₹1,000" in owner.text(f"/projects/{project}")


def test_cheaper_confirmation_owes_nothing_and_says_so(owner):
    project, ask = confirmed(owner, "1500")
    words = "You billed ₹500 more than agreed"
    home, page = owner.text("/"), owner.text(f"/projects/{project}")
    assert "Nothing to bill now. Check the bills below." in home and "All billed" not in home and words in home
    assert "Not billed yet: ₹0" in page and words in page
    assert words in owner.text(f"/items/{ask}")
    [row] = csv_rows(owner)
    assert row["Amount (INR)"] == "0.00" and row["Billing note"] == words
    assert "/unbilled.csv" in owner.get("/").get_data(as_text=True)


def test_same_price_stays_billed_and_can_be_undone(owner):
    project, ask = confirmed(owner, "2000")
    assert "Not billed yet: ₹0" in owner.text(f"/projects/{project}") and csv_rows(owner) == []
    assert "Billed on" in owner.text(f"/items/{ask}")
    owner.ok(owner.undo(ask))
    assert "Not billed yet: ₹2,000" in owner.text(f"/projects/{project}")
    assert "already billed" not in text_of(owner.get("/"))


def test_unbilled_note_confirmed_dearer_owes_it_all(owner):
    project, _ask = confirmed(owner, "3000", billed=False)
    page = owner.text(f"/projects/{project}")
    assert "Not billed yet: ₹3,000" in page and "already billed" not in page
