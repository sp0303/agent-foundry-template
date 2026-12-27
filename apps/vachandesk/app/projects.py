"""A project: the tally, its extras, the starting scope and the statement."""
import json

from flask import Blueprint, g, redirect, render_template, request, url_for

from . import auth, clients, clock, drafting, forms, items, settings, tally
from .db import tx
from .items import Refused

bp = Blueprint("projects", __name__)

LOCKED_FIELDS = ("agreed_price", "included", "not_included", "delivery_date")


def is_locked(rows):
    now = clock.now()
    return any(r["status"] == "approved"
               or (r["kind"] == "scope" and r["status"] == "sent" and now < r["expires_at"])
               for r in rows)


STEP = {"noted": 0, "sent": 0, "asked": 1, "replied": 2, "billed": 4, "set_aside": 5}
CLOSING = 3  # approved, declined, withdrawn, removed


def timeline(rows, billed, questions):
    """Newest first: (instant, text key, item title)."""
    titles = {r["id"]: r["title"] for r in rows}
    events = []
    for r in rows:
        if r["kind"] == "noted":
            events.append((r["created_at"], "noted", r["title"], r["id"]))
            if r["status"] == "removed":
                events.append((r["closed_at"], "removed", r["title"], r["id"]))
            continue
        if r["sent_at"] is not None:
            events.append((r["sent_at"], "sent", r["title"], r["id"]))
        if r["closed_at"] is not None:
            events.append((r["closed_at"], r.get("answer") or r["status"], r["title"], r["id"]))
        if r.get("set_aside_at") is not None:
            events.append((r["set_aside_at"], "set_aside", r["title"], r["id"]))
    for item_id, at in billed.items():
        if item_id in titles:
            events.append((at, "billed", titles[item_id], item_id))
    for q in questions:
        if q["item_id"] in titles:
            events.append((q["asked_at"], "asked", titles[q["item_id"]], q["item_id"]))
            if q["replied_at"] is not None:
                events.append((q["replied_at"], "replied", titles[q["item_id"]], q["item_id"]))
    # Times are whole seconds; within one second an item's steps keep their natural order.
    events.sort(key=lambda e: (e[0], e[3], STEP.get(e[1], CLOSING)), reverse=True)
    return events


def _load(store, project_id):
    project = store.get("projects", project_id)
    client = store.get("clients", project["client_id"])
    rows = items.rows(store, project_id)
    return project, client, rows, items.billed(store)


@bp.get("/projects/<int:project_id>")
def view(project_id):
    store = g.store
    with tx(write=False):
        project, client, rows, billed = _load(store, project_id)
        undo = items.billing_ids(store)
        questions = store.query(
            "SELECT q.* FROM questions q JOIN items_now i ON i.id=q.item_id "
            "WHERE q.workspace_id=:wid AND i.project_id=:pid", {"pid": project_id})
    figures = tally.project(project["agreed_paise"], project["delivery_date"], rows, billed,
                            items.set_aside_billed(store))
    later_of = items.later_by_id(rows)
    now = clock.now()
    answered = tally.answered_notes(rows)
    extras, scope = [], None
    for row in rows:
        entry = {"item": row, "state": items.view_state(row, later_of[row["id"]], now),
                 "billed": row["id"] in billed, "answered": row["id"] in answered,
                 "already": figures["already"].get(row["id"], 0),
                 "refused": figures["refused"].get(row["id"]), "undo": undo.get(row["id"]),
                 "counted": row["id"] in figures["counted_ids"],
                 "set_aside_billed": figures["set_aside_billed"].get(row["id"]),
                 "held": row["id"] in figures["held"]}
        if row["kind"] == "scope":
            scope = entry
        elif entry["state"] != "removed":
            extras.append(entry)
    extras.reverse()
    created = (project["created_at"], "project", project["title"], 0)
    return render_template(
        "project.html", project=project, client=client, figures=figures, extras=extras,
        scope=scope, events=timeline(rows, billed, questions) + [created],
        locked=is_locked(rows), marks=drafting.marks(store))


@bp.route("/projects/<int:project_id>/edit", methods=["GET", "POST"])
def edit(project_id):
    store = g.store
    project = store.get("projects", project_id)
    client = store.get("clients", project["client_id"])

    def page(values, errors, locked, status=200):
        return render_template("project_form.html", client=client, project=project,
                               locked=locked, values=values, errors=errors), status

    if request.method == "GET":
        values = {**project, "agreed_price": forms.money.field(project["agreed_paise"])}
        values = {k: ("" if v is None else v) for k, v in values.items()}
        return page(values, {}, is_locked(items.rows(store, project_id)))
    form = forms.Form(request.form)
    with tx():
        locked = is_locked(items.rows(store, project_id))
        if locked:
            if any(name in request.form for name in LOCKED_FIELDS):
                raise Refused("error.project.locked")
            values = {"title": form.text("title", required="error.project.title")}
        else:
            values = clients.read_project(form)
        if not form.errors:
            store.update("projects", project_id, values)
    if form.errors:
        return page(request.form, form.errors, locked, 400)
    auth.flash("flash.project_saved")
    return redirect(url_for("projects.view", project_id=project_id), 303)


@bp.post("/projects/<int:project_id>/scope")
def scope(project_id):
    item_id = items.send_scope(g.store, project_id, settings.limits(g.store))
    return redirect(url_for("extras.share", item_id=item_id), 303)


def _set_aside_rows(project, rows):
    """Set-aside answers, oldest first, until a later version has an answer that stands."""
    later = items.successors(rows)

    def replaced(row):
        while row["id"] in later:
            row = later[row["id"]]
            if row["status"] in tally.ANSWERED:
                return True
        return False

    gone = [r for r in rows if r["status"] == "set_aside" and not replaced(r)]
    return sorted(gone, key=lambda r: (r["closed_at"], r["id"]))


@bp.get("/projects/<int:project_id>/statement")
def statement(project_id):
    store = g.store
    with tx(write=False):
        project, client, rows, billed = _load(store, project_id)
        records = {a["item_id"]: a for a in store.query(
            "SELECT a.* FROM approvals a JOIN items_now i ON i.id=a.item_id "
            "WHERE a.workspace_id=:wid AND i.project_id=:pid", {"pid": project_id})}
    figures = tally.project(project["agreed_paise"], project["delivery_date"], rows, billed)
    approved, noted, confirmed_scope = [], [], None
    for row in rows:
        if row["kind"] == "scope" and row["status"] == "approved":
            record = records[row["id"]]
            confirmed_scope = {"name": record["approver_name"], "at": record["approved_at"],
                               "shown": json.loads(record["shown_json"])}
        elif row["id"] not in figures["counted_ids"]:
            continue
        elif row["kind"] == "noted":
            noted.append(row)
        else:
            record = records[row["id"]]
            approved.append({**json.loads(record["shown_json"]), "name": record["approver_name"],
                             "at": record["approved_at"]})
    approved.sort(key=lambda r: r["at"])
    noted.sort(key=lambda r: (r["agreed_on"], r["id"]))
    wording = confirmed_scope["shown"] if confirmed_scope else project
    return render_template(
        "statement.html", project=project, client=client, figures=figures, approved=approved,
        noted=noted, scope=confirmed_scope, wording=wording, today=clock.today().isoformat(),
        set_aside=_set_aside_rows(project, rows))
