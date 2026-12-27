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


BLOCK_CLASS = {
    "asked": "block--asked",
    "wait": "block--wait",
    "waiting": "block--wait",
    "to_bill": "block--yes",
    "billed": "block--billed",
}

FOLD_LABEL = {
    "waiting": "block.more_waiting",
    "to_bill": "block.more_to_bill",
    "billed": "block.billed_group",
}


def _attach_nudge(entry, workspace):
    entry["nudge_url"] = None
    phone = entry["client"]["phone"]
    link = links.url(entry["item"]) if phone else None
    if link:
        text = messages.body(entry["item"], entry["project"], entry["client"], workspace,
                             link, "nudge")
        entry["nudge_url"] = messages.whatsapp(phone, text)
    nudged = entry["item"]["nudged_at"]
    entry["nudged_today"] = nudged is not None and views.days_ago(nudged) == 0


def _item_title(item, project):
    return t("item.scope_name", project=project["title"]) if item["kind"] == "scope" else item["title"]


def _approved_date(item, records):
    if item["kind"] == "noted":
        return item["agreed_on"]
    record = records.get(item["id"])
    return clock.local(record["approved_at"]).date().isoformat() if record else None


def _single_block(row):
    return {
        "folded": False,
        "kind": row["kind"],
        "block_class": BLOCK_CLASS[row["kind"]],
        "step": row["step"],
        "amount_paise": row["amount_paise"],
        "full_price_paise": row["full_price_paise"],
        "row": row,
    }


def fold_group(rows, kind, keep_first=True, fold_open=False):
    """Turn ordered tower rows of one kind into at most two blocks (spec 3.4).
    Two or fewer stay as single blocks. More than two fold: all billed rows go in one fold,
    while waiting and to_bill keep the first row out and fold the rest."""
    if len(rows) <= 2:
        return [_single_block(row) for row in rows]
    head, folded = ([rows[0]], rows[1:]) if keep_first else ([], rows)
    sum_paise = sum(row["amount_paise"] for row in folded)
    fold = {
        "folded": True,
        "kind": kind,
        "block_class": BLOCK_CLASS[kind],
        "label_key": FOLD_LABEL[kind],
        "count": len(folded),
        "sum_paise": sum_paise,
        "step": views.step(sum_paise),
        "open": bool(fold_open),
        "rows": folded,
    }
    return [_single_block(row) for row in head] + [fold]


def more_if_yes_paise(project, open_items):
    """Extra integer paise added to project's true total if all open waiting extras are approved.
    Never counts a noted extra twice, and ignores starting scopes and no-charge extras."""
    open_extras = [i for i in open_items if i["kind"] == "extra"]
    if not open_extras:
        return 0
    live = tally.counted(project["items"])
    confirmed = {i["confirms_id"] for i in open_extras if i["confirms_id"]}
    kept = [i for i in live if i["id"] not in confirmed]
    after = (project["agreed_paise"]
             + sum(i["price_paise"] or 0 for i in kept)
             + sum(i["price_paise"] or 0 for i in open_extras))
    return max(0, after - project["figures"]["total"])


def job_sort_key(job):
    """Order of jobs (spec 3.4):
    0 question (oldest first), 1 expiring today or tomorrow (soonest first),
    2 resend links, 3 money to bill (largest first), 4 only waiting (soonest first).
    Ties break by project id."""
    if job["oldest_asked_at"] is not None:
        return (0, job["oldest_asked_at"], job["id"])
    if job["expiring_soon_until"] is not None:
        return (1, job["expiring_soon_until"], job["id"])
    if job["has_resend"]:
        return (2, 0, job["id"])
    if job["unbilled_paise"] > 0:
        return (3, -job["unbilled_paise"], job["id"])
    return (4, job["soonest_valid_until"] or "9999-12-31", job["id"])


def _waiting_row(item, project, client, entry, question=None, question_count=0):
    valid_until = item["valid_until"]
    left = views.days_left(valid_until) if valid_until else None
    is_scope = item["kind"] == "scope"
    price = 0 if is_scope else (item["price_paise"] or 0)
    return {
        "id": item["id"],
        "kind": "asked" if question is not None else "wait",
        "item_kind": item["kind"],
        "is_scope": is_scope,
        "title": _item_title(item, project),
        "amount_paise": price,
        "full_price_paise": price,
        "already_paise": 0,
        "step": views.step(price),
        "noted": False,
        "no_charge": False,
        "confirms_id": item["confirms_id"],
        "valid_until": valid_until,
        "days_left": left,
        "expiring_soon": left is not None and left <= 1,
        "sent_at": item["sent_at"],
        "date": None,
        "asked_at": question["asked_at"] if question is not None else None,
        "question_id": question["id"] if question is not None else None,
        "question_text": question["text"] if question is not None else None,
        "question_count": question_count,
        "billed_at": None,
        "billing_id": None,
        "billing_note": "",
        "nudge_url": entry.get("nudge_url"),
        "nudged_today": bool(entry.get("nudged_today")),
        "has_phone": bool(client["phone"]),
    }


def _counted_row(kind, item, project, amount_paise, already_paise, date,
                 billing_note="", billed_at=None, billing_id=None):
    full_price = item["price_paise"] or 0
    return {
        "id": item["id"],
        "kind": kind,
        "item_kind": item["kind"],
        "is_scope": False,
        "title": _item_title(item, project),
        "amount_paise": amount_paise,
        "full_price_paise": full_price,
        "already_paise": already_paise,
        "step": views.step(full_price),
        "noted": item["kind"] == "noted",
        "no_charge": False,
        "confirms_id": item["confirms_id"],
        "valid_until": None,
        "days_left": None,
        "expiring_soon": False,
        "sent_at": item["sent_at"],
        "date": date,
        "asked_at": None,
        "question_id": None,
        "question_text": None,
        "question_count": 0,
        "billed_at": billed_at,
        "billing_id": billing_id,
        "billing_note": billing_note,
        "nudge_url": None,
        "nudged_today": False,
        "has_phone": bool(project["client"]["phone"]),
    }


def build_jobs(data, shown, pager, records, billing_ids, all_open):
    """Build ordered Home job towers from the clipped rows, keeping every job-level figure
    exact over the full project (spec 3.4)."""
    project_of = {p["id"]: p for p in data["projects"]}
    item_of = {i["id"]: i for i in data["items"]}
    billed_map = data["billed"]

    all_open_by_project = {}
    for entry in all_open:
        all_open_by_project.setdefault(entry["project"]["id"], []).append(entry["item"])

    waiting_by_item = {e["item"]["id"]: e for e in shown["waiting"]}
    asked_by_item = {}
    for q in shown["questions"]:
        item = q["item"]
        if item["no_charge"]:
            continue
        item_id = item["id"]
        prev = asked_by_item.get(item_id)
        if prev is None:
            asked_by_item[item_id] = {"entry": waiting_by_item.get(item_id, q),
                                      "question": q, "count": 1}
        else:
            prev["count"] += 1
            if (q["asked_at"], q["id"]) < (prev["question"]["asked_at"], prev["question"]["id"]):
                prev["question"] = q

    asked_by_project = {}
    for item_id, info in asked_by_item.items():
        pid = info["entry"]["project"]["id"]
        asked_by_project.setdefault(pid, []).append(info)

    wait_by_project = {}
    for entry in shown["waiting"]:
        item = entry["item"]
        if item["no_charge"] or item["id"] in asked_by_item:
            continue
        wait_by_project.setdefault(entry["project"]["id"], []).append(entry)

    owed_by_project = {}
    for row in shown["owed"]:
        item = item_of[row["id"]]
        if item["no_charge"]:
            continue
        owed_by_project.setdefault(item["project_id"], []).append((row, item))

    resend_by_project = {}
    for entry in shown["resend"]:
        resend_by_project.setdefault(entry["project"]["id"], []).append(entry)

    active_ids = (set(asked_by_project) | set(wait_by_project)
                  | set(owed_by_project) | set(resend_by_project))

    pager_name = pager["name"] if pager else None
    waiting_fold_open = pager_name in ("waiting", "questions")
    owed_fold_open = pager_name == "owed"

    jobs = []
    for pid in active_ids:
        project = project_of[pid]
        client = project["client"]
        figures = project["figures"]

        asked_rows = [
            _waiting_row(info["entry"]["item"], project, client, info["entry"],
                         question=info["question"], question_count=info["count"])
            for info in asked_by_project.get(pid, [])
        ]
        asked_rows.sort(key=lambda r: (r["asked_at"], r["id"]))

        wait_rows = [
            _waiting_row(entry["item"], project, client, entry)
            for entry in wait_by_project.get(pid, [])
        ]
        wait_rows.sort(key=lambda r: (r["valid_until"] or "9999-12-31", r["id"]))

        combined_waiting = asked_rows + wait_rows

        to_bill_rows = [
            _counted_row(
                "to_bill", item, project,
                amount_paise=row["price_paise"],
                already_paise=figures["already"].get(item["id"], 0),
                date=row["date"],
                billing_note=row["billing_note"],
            )
            for row, item in owed_by_project.get(pid, [])
        ]
        to_bill_rows.sort(key=lambda r: (-r["amount_paise"], r["id"]))

        line = tally.lines(project["items"])
        line_billed_at = {}
        for item in project["items"]:
            at = billed_map.get(item["id"])
            if at is not None:
                key = line[item["id"]]
                line_billed_at[key] = max(line_billed_at.get(key, 0), at)

        owed_ids = {i["id"] for i in figures["unbilled_items"]}
        billed_rows = []
        for item in project["items"]:
            item_id = item["id"]
            already = figures["already"].get(item_id, 0)
            price = item["price_paise"] or 0
            covered = already > 0 and already >= price
            if (item_id not in figures["counted_ids"] or item["no_charge"] or item_id in owed_ids
                    or (item_id not in billed_map and not covered)):
                continue
            note = (t("billing.over", amount=money.fmt(already - price))
                    if already > price else "")
            billed_rows.append(_counted_row(
                "billed", item, project,
                amount_paise=price,
                already_paise=already,
                date=_approved_date(item, records),
                billing_note=note,
                billed_at=billed_map.get(item_id, line_billed_at.get(line[item_id], 0)),
                billing_id=billing_ids.get(item_id),
            ))
        billed_rows.sort(key=lambda r: (r["billed_at"], r["id"]), reverse=True)

        scope_asked = [_single_block(r) for r in asked_rows if r["is_scope"]]
        scope_wait = [_single_block(r) for r in wait_rows if r["is_scope"]]
        waiting_extras = [r for r in combined_waiting if not r["is_scope"]]
        if any(r["kind"] == "asked" for r in waiting_extras):
            folded_waiting = fold_group(waiting_extras, "waiting", keep_first=True,
                                        fold_open=waiting_fold_open)
            waiting_blocks = scope_asked + folded_waiting[:1] + scope_wait + folded_waiting[1:]
        else:
            waiting_blocks = (scope_asked + scope_wait
                              + fold_group(waiting_extras, "waiting", keep_first=True,
                                           fold_open=waiting_fold_open))

        noted_billed = [r for r in billed_rows if r["billing_note"]]
        foldable_billed = [r for r in billed_rows if not r["billing_note"]]
        billed_blocks = ([_single_block(r) for r in noted_billed]
                         + fold_group(foldable_billed, "billed", keep_first=False,
                                      fold_open=False))

        blocks = (waiting_blocks
                  + fold_group(to_bill_rows, "to_bill", keep_first=True,
                               fold_open=owed_fold_open)
                  + billed_blocks)

        expiring_dates = [r["valid_until"] for r in combined_waiting if r["expiring_soon"]]
        all_valid_dates = [r["valid_until"] for r in combined_waiting if r["valid_until"]]
        open_items = all_open_by_project.get(pid, [])
        full_open_tower_count = sum(1 for i in open_items if not i["no_charge"])
        resend_entries = resend_by_project.get(pid, [])

        job = {
            "id": pid,
            "title": project["title"],
            "client_id": client["id"],
            "client_name": client["name"],
            "client_contact": client["contact"],
            "client_phone": client["phone"] or "",
            "gst_mode": project["gst_mode"],
            "agreed_paise": project["agreed_paise"],
            "agreed_step": views.step(project["agreed_paise"]),
            "now_paise": figures["total"],
            "unbilled_paise": figures["unbilled"],
            "unbilled_noted_paise": figures["unbilled_noted"],
            "goodwill_paise": figures["goodwill"],
            "more_if_yes_paise": more_if_yes_paise(project, open_items),
            "oldest_asked_at": asked_rows[0]["asked_at"] if asked_rows else None,
            "expiring_soon_until": min(expiring_dates) if expiring_dates else None,
            "soonest_valid_until": min(all_valid_dates) if all_valid_dates else None,
            "has_resend": bool(resend_entries),
            "resend": resend_entries,
            "clipped_waiting": full_open_tower_count > len(combined_waiting),
            "clipped_owed": len(figures["unbilled_items"]) > len(to_bill_rows),
            "blocks": blocks,
            "base": {
                "amount_paise": project["agreed_paise"],
                "step": views.step(project["agreed_paise"]),
            },
            "has_waiting": bool(combined_waiting),
            "has_to_bill": bool(to_bill_rows),
            "has_billed": bool(billed_rows),
        }
        key = job_sort_key(job)
        job["rank"] = key[0]
        job["_sort_key"] = key
        jobs.append(job)

    jobs.sort(key=lambda j: j.pop("_sort_key"))
    return jobs


@bp.get("/")
def index():
    store = g.store
    now = clock.now()
    with tx(write=False):
        data = load(store)
        records = approvals(store)
        billing_ids = items.billing_ids(store)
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
    expiring_soon = []
    for entry in waiting:
        valid_until = entry["item"]["valid_until"]
        left = views.days_left(valid_until) if valid_until else None
        if left is not None and left <= 1:
            entry["days_left"] = left
            expiring_soon.append(entry)
    expiring_soon.sort(key=lambda e: (e["item"]["valid_until"], e["item"]["id"]))
    totals = [p for p in data["projects"] if p["figures"]["counted_ids"]]
    totals.sort(key=lambda p: p["figures"]["total"] - p["agreed_paise"], reverse=True)
    lists = {"questions": asked, "owed": owed, "over": over, "resend": resend,
             "waiting": waiting, "expiring": expiring_soon, "closed": closed}
    shown, pager = clip(lists)
    shown_waiting_ids = set()
    for entry in shown["waiting"]:
        _attach_nudge(entry, g.workspace)
        shown_waiting_ids.add(entry["item"]["id"])
    for q in shown["questions"]:
        if q["item_id"] not in shown_waiting_ids:
            _attach_nudge(q, g.workspace)

    jobs = build_jobs(data, shown, pager, records, billing_ids, waiting)
    item_of = {i["id"]: i for i in data["items"]}
    full_active_ids = (
        {item_of[r["id"]]["project_id"] for r in owed}
        | {e["project"]["id"] for e in waiting}
        | {q["project"]["id"] for q in asked}
        | {e["project"]["id"] for e in resend}
        | {p["id"] for p in data["projects"]
           if p["figures"]["overbilled"] or p["figures"]["held"]}
    )
    quiet = [p for p in totals if p["id"] not in full_active_ids][:5]

    open_by_project = {}
    for entry in waiting:
        open_by_project.setdefault(entry["project"]["id"], []).append(entry["item"])
    waiting_total = sum(more_if_yes_paise(p, open_by_project.get(p["id"], []))
                        for p in data["projects"])

    free_waiting = [e for e in shown["waiting"] if e["item"]["no_charge"]]

    return render_template(
        "home.html", shown=shown, pager=pager, removed=removed, count={k: len(v) for k, v in lists.items()},
        headline=sum(r["price_paise"] for r in owed),
        headline_noted=sum(r["price_paise"] for r in owed if r["noted"]),
        waiting_total=waiting_total, expiring_soon=expiring_soon, free_waiting=free_waiting,
        totals=totals[:5], jobs=jobs, quiet=quiet,
        goodwill=sum(p["figures"]["goodwill"] for p in data["projects"]),
        any_billed=bool(data["billed"]))


@bp.get("/unbilled.csv")
def unbilled_list():
    with tx(write=False):
        data = load(g.store)
        body = export.unbilled_csv(unbilled_rows(g.store, data)
                                   + unbilled_rows(g.store, data, over=True))
    return Response(body, mimetype="text/csv", headers={
        "Content-Disposition": f'attachment; filename="unbilled-{clock.today().isoformat()}.csv"'})
