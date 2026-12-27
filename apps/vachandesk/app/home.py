"""Home: what you have not billed, then what needs doing."""

from flask import Blueprint, Response, g, render_template, request

from . import clock, export, items, links, messages, money, tally, views
from .db import tx
from .text import t

bp = Blueprint("home", __name__)

RECENT = 30 * 86400
SHORT, LONG = 20, 100  # rows of a list on Home; rows to a page under "Show all"


def clip(lists):
    """What Home prints of each list, so that the page never grows with the data. Totals and
    counts are worked out from the whole lists, not from these."""
    wanted = request.args.get("show")
    shown, pager = {}, None
    for name, rows in lists.items():
        if name != wanted:
            shown[name] = rows[:SHORT]
            continue
        pages = max(1, (len(rows) + LONG - 1) // LONG)
        page = min(max(request.args.get("page", 1, type=int), 1), pages)
        shown[name] = rows[(page - 1) * LONG:page * LONG]
        pager = {"name": name, "page": page, "pages": pages}
    return shown, pager


def load(store):
    """Every project with its items and figures, in one pass."""
    clients = {c["id"]: c for c in store.query("SELECT * FROM clients WHERE workspace_id=:wid")}
    projects = store.query("SELECT * FROM projects WHERE workspace_id=:wid ORDER BY id")
    everything = items.rows(store)
    billed = items.billed(store)
    set_aside = items.set_aside_billed(store)
    by_project = {}
    for row in everything:
        by_project.setdefault(row["project_id"], []).append(row)
    for project in projects:
        project["client"] = clients[project["client_id"]]
        project["items"] = by_project.get(project["id"], [])
        project["figures"] = tally.project(project["agreed_paise"], project["delivery_date"],
                                           project["items"], billed, set_aside)
    return {"clients": clients, "projects": projects, "items": everything, "billed": billed}


def approvals(store):
    return {a["item_id"]: a for a in store.query("SELECT * FROM approvals WHERE workspace_id=:wid")}


def _row(project, item, records, owed, note, status=None, billing=None):
    record = records.get(item["id"])
    noted = item["kind"] == "noted"
    if item["status"] == "set_aside":  # the name typed is not the client's
        approved_by, day = "", clock.local(item["set_aside_at"]).date().isoformat()
    elif noted:
        approved_by, day = "", item["agreed_on"]
    else:
        approved_by = record["approver_name"]
        day = clock.local(record["approved_at"]).date().isoformat()
    return {
        "id": item["id"], "client": project["client"]["name"],
        "project": project["title"], "title": item["title"],
        "price_paise": owed, "gst": t("gst." + item["gst_mode"]),
        "days": item["extra_days"], "noted": noted,
        "confirmation": status or (t("noted.words") if noted else t("csv.approved")),
        "approved_by": approved_by, "date": day,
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
            if over and item.get("set_aside_billed"):
                owed, status = 0, t("csv.set_aside")
                note = t("billing.set_aside", amount=money.fmt(item["over_paise"]))
            elif over and item.get("refused"):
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
        elif state in ("declined", "expired", "set_aside") and not later:
            ended = {"declined": item["closed_at"], "expired": item["expires_at"],
                     "set_aside": item["set_aside_at"]}[state]
            if now - ended <= RECENT:
                entry["ended"] = ended
                closed.append(entry)
    waiting.sort(key=lambda e: (e["item"]["sent_at"], e["item"]["id"]))
    closed.sort(key=lambda e: e["ended"], reverse=True)
    asked = [{**q, **open_ids[q["item_id"]]} for q in questions if q["item_id"] in open_ids]
    totals = [p for p in data["projects"] if p["figures"]["counted_ids"]]
    totals.sort(key=lambda p: p["figures"]["total"] - p["agreed_paise"], reverse=True)
    lists = {"questions": asked, "owed": owed, "over": over, "resend": resend,
             "waiting": waiting, "closed": closed}
    shown, pager = clip(lists)
    for entry in shown["waiting"]:
        entry["nudge_url"] = None
        phone = entry["client"]["phone"]
        link = links.url(entry["item"]) if phone else None
        if link:
            text = messages.body(entry["item"], entry["project"], entry["client"], g.workspace,
                                 link, "nudge")
            entry["nudge_url"] = messages.whatsapp(phone, text)
        nudged = entry["item"]["nudged_at"]
        entry["nudged_today"] = nudged is not None and views.days_ago(nudged) == 0

    return render_template(
        "home.html", shown=shown, pager=pager, removed=removed, count={k: len(v) for k, v in lists.items()},
        headline=sum(r["price_paise"] for r in owed),
        headline_noted=sum(r["price_paise"] for r in owed if r["noted"]),
        totals=totals[:5], goodwill=sum(p["figures"]["goodwill"] for p in data["projects"]),
        any_billed=bool(data["billed"]))


@bp.get("/unbilled.csv")
def unbilled_list():
    with tx(write=False):
        data = load(g.store)
        body = export.unbilled_csv(unbilled_rows(g.store, data)
                                   + unbilled_rows(g.store, data, over=True))
    return Response(body, mimetype="text/csv", headers={
        "Content-Disposition": f'attachment; filename="unbilled-{clock.today().isoformat()}.csv"'})
