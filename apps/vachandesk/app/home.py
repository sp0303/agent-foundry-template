"""Home: what you have not billed, then what needs doing."""

from flask import Blueprint, Response, g, render_template

from . import clock, export, items, links, messages, money, tally, views
from .db import tx
from .text import t

bp = Blueprint("home", __name__)

RECENT = 30 * 86400


def load(store):
    """Every project with its items and figures, in one pass."""
    clients = {c["id"]: c for c in store.query("SELECT * FROM clients WHERE workspace_id=:wid")}
    projects = store.query("SELECT * FROM projects WHERE workspace_id=:wid ORDER BY id")
    everything = items.rows(store)
    billed = items.billed(store)
    by_project = {}
    for row in everything:
        by_project.setdefault(row["project_id"], []).append(row)
    for project in projects:
        project["client"] = clients[project["client_id"]]
        project["items"] = by_project.get(project["id"], [])
        project["figures"] = tally.project(project["agreed_paise"], project["delivery_date"],
                                           project["items"], billed)
    return {"clients": clients, "projects": projects, "items": everything, "billed": billed}


def approvals(store):
    return {a["item_id"]: a for a in store.query("SELECT * FROM approvals WHERE workspace_id=:wid")}


def _row(project, item, records, owed, note, status=None, billing=None):
    record = records.get(item["id"])
    noted = item["kind"] == "noted"
    return {
        "id": item["id"], "client": project["client"]["name"],
        "project": project["title"], "title": item["title"],
        "price_paise": owed, "gst": t("gst." + item["gst_mode"]),
        "days": item["extra_days"], "noted": noted,
        "confirmation": status or (t("noted.words") if noted else t("csv.approved")),
        "approved_by": "" if noted else record["approver_name"],
        "date": item["agreed_on"] if noted
                else clock.local(record["approved_at"]).date().isoformat(),
        "billing_note": note, "billing": billing}


def unbilled_rows(store, data, over=False):
    """The items behind the headline figure, oldest first. With `over`, the ones billed for more
    than was agreed: nothing is owed on them."""
    records = approvals(store)
    named = items.billing_ids(store) if over else {}
    rows = []
    for project in data["projects"]:
        for item in project["figures"]["overbilled" if over else "unbilled_items"]:
            status = None
            if over and item.get("refused"):
                owed, status = 0, t("csv.declined")
                note = t("billing.refused", amount=money.fmt(item["over_paise"]))
            elif over:
                owed, note = 0, t("billing.over", amount=money.fmt(item["over_paise"]))
            else:
                owed = item["owed_paise"]
                note = t("billing.already", amount=money.fmt(item["already_paise"])) \
                    if item["already_paise"] else ""
            rows.append(_row(project, item, records, owed, note, status, named.get(item["id"])))
    return sorted(rows, key=lambda r: (r["date"], r["id"]))


@bp.get("/")
def index():
    store = g.store
    now = clock.now()
    with tx(write=False):
        data = load(store)
        owed = unbilled_rows(store, data)
        over = unbilled_rows(store, data, over=True)
        cut = items.dead(store)
        questions = store.query(
            "SELECT * FROM questions WHERE workspace_id=:wid AND reply IS NULL ORDER BY asked_at, id")
    later_of = items.later_by_id(data["items"])
    project_of = {p["id"]: p for p in data["projects"]}

    waiting, closed, open_ids, resend = [], [], {}, []
    removed = {i["id"] for i in data["items"] if i["status"] == "removed"}
    for item in data["items"]:
        later = later_of[item["id"]]
        state = items.view_state(item, later, now)
        project = project_of[item["project_id"]]
        entry = {"item": item, "project": project, "client": project["client"], "state": state}
        # Closed by the cut itself: the link was live then, and the client is waiting on a new one.
        if (state in ("withdrawn", "updating") and cut.get(item["id"]) == item["closed_at"]
                and item["link_dropped_at"] is None and item["confirms_id"] not in removed):
            resend.append(entry)
        if state == "open":
            open_ids[item["id"]] = entry
            waiting.append(entry)
        elif state in ("declined", "expired") and not later:
            ended = item["closed_at"] if state == "declined" else item["expires_at"]
            if now - ended <= RECENT:
                entry["ended"] = ended
                closed.append(entry)
    waiting.sort(key=lambda e: (e["item"]["sent_at"], e["item"]["id"]))
    closed.sort(key=lambda e: e["ended"], reverse=True)
    for entry in waiting:
        entry["nudge_url"] = None
        phone = entry["client"]["phone"]
        link = links.url(entry["item"]) if phone else None
        if link:
            text = messages.body(entry["item"], entry["project"], entry["client"], g.workspace,
                                 link, "nudge")
            entry["nudge_url"] = messages.whatsapp(phone, text)
        nudged = entry["item"]["nudged_at"]
        entry["nudged_today"] = nudged is not None and views.days_ago(nudged) == 0

    asked = [{**q, **open_ids[q["item_id"]]} for q in questions if q["item_id"] in open_ids]
    totals = [p for p in data["projects"] if p["figures"]["counted_ids"]]
    totals.sort(key=lambda p: p["figures"]["total"] - p["agreed_paise"], reverse=True)
    return render_template(
        "home.html", owed=owed, over=over, headline=sum(r["price_paise"] for r in owed),
        headline_noted=sum(r["price_paise"] for r in owed if r["noted"]),
        totals=totals[:5], goodwill=sum(p["figures"]["goodwill"] for p in data["projects"]),
        questions=asked, resend=resend, waiting=waiting, closed=closed, any_billed=bool(data["billed"]))


@bp.get("/unbilled.csv")
def unbilled_list():
    with tx(write=False):
        data = load(g.store)
        body = export.unbilled_csv(unbilled_rows(g.store, data)
                                   + unbilled_rows(g.store, data, over=True))
    return Response(body, mimetype="text/csv", headers={
        "Content-Disposition": f'attachment; filename="unbilled-{clock.today().isoformat()}.csv"'})
