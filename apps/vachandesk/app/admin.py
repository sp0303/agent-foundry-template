"""Super admin screens, operator acting mode, audit log, AI costs and account links."""
import calendar
import copy
import re
from datetime import date

from flask import Blueprint, abort, current_app, g, redirect, render_template, request, url_for

from . import auth, clock, db
from .text import t

bp = Blueprint("admin", __name__, url_prefix="/admin")

USD_TO_INR = 84
MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MASK_KEYS = {
    "token_hash", "csrf_token", "link_hash", "link_nonce",
    "invite_hash", "google_sub", "secret",
}
PRIMARY_KEYS = {
    "workspaces": "id",
    "clients": "id",
    "projects": "id",
    "items": "id",
    "approvals": "item_id",
    "questions": "id",
    "billings": "id",
    "fresh_links": "link_hash",
    "dead_links": "link_hash",
    "set_asides": "item_id",
}
RECORD_TABLES = (
    "clients", "projects", "items", "approvals", "questions", "billings", "set_asides",
)
LOGGED_GET_ENDPOINTS = frozenset({
    "settings.download",
    "home.unbilled_list",
    "projects.statement",
})


@bp.before_request
def require_admin():
    """Every admin route answers 404 to non-admins, GET and POST."""
    if not auth.is_admin():
        abort(404)


# ---- formatting and helpers ------------------------------------------------

def _rate():
    return current_app.config.get("USD_TO_INR", USD_TO_INR)


def _fmt_usd(micro_usd):
    if micro_usd is None:
        return t("admin.col_unknown")
    dollars = micro_usd / 1_000_000
    if 0 < abs(dollars) < 1:
        return f"${dollars:.4f}"
    return f"${dollars:,.2f}"


def _fmt_inr(micro_usd, rate=None):
    if micro_usd is None:
        return t("admin.col_unknown")
    inr = (micro_usd / 1_000_000) * (_rate() if rate is None else rate)
    if 0 < abs(inr) < 1:
        return f"₹{inr:.4f}"
    return f"₹{inr:,.2f}"


def _fmt_minutes(seconds):
    if not seconds:
        return "0.0"
    return f"{seconds / 60:.1f}"


def _is_sensitive(key):
    low = key.lower()
    return (
        low in MASK_KEYS
        or low.endswith("_hash")
        or low.endswith("_token")
        or low.endswith("_nonce")
        or "secret" in low
    )


def _mask_row(row):
    if row is None:
        return None
    out = {}
    for k, v in row.items():
        if _is_sensitive(k) and v not in (None, ""):
            out[k] = "[masked]"
        else:
            out[k] = v
    return out


def _raw_row_key(table, row, fallback_idx):
    pk = PRIMARY_KEYS.get(table, "id")
    if pk in row and row[pk] is not None:
        return (pk, row[pk])
    return ("_idx", fallback_idx)


def _display_row_id(key):
    pk, val = key
    if _is_sensitive(pk) and val not in (None, ""):
        return "[masked]"
    return val


def _diff_tables(before_tables, after_tables):
    """Compare two workspace table dicts table by table and row by row."""
    changes = []
    before_tables = before_tables or {}
    after_tables = after_tables or {}
    for table in sorted(set(before_tables) | set(after_tables)):
        old_rows = before_tables.get(table) or []
        new_rows = after_tables.get(table) or []
        old_map = {_raw_row_key(table, r, i): r for i, r in enumerate(old_rows)}
        new_map = {_raw_row_key(table, r, i): r for i, r in enumerate(new_rows)}
        for key in sorted(set(old_map) | set(new_map), key=lambda k: str(k[1])):
            old = old_map.get(key)
            new = new_map.get(key)
            if old == new:
                continue
            changes.append({
                "table": table,
                "id": _display_row_id(key),
                "before": _mask_row(old),
                "after": _mask_row(new),
            })
    return changes


def _current_month():
    return clock.today().strftime("%Y-%m")


def _parse_month(raw):
    today = clock.today()
    month_str = (raw or "").strip()
    match = MONTH_RE.match(month_str)
    if match:
        year, month = int(match.group(1)), int(match.group(2))
        if 1 <= month <= 12:
            last = calendar.monthrange(year, month)[1]
            return f"{year:04d}-{month:02d}", f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{last:02d}"
    last = calendar.monthrange(today.year, today.month)[1]
    ym = f"{today.year:04d}-{today.month:02d}"
    return ym, f"{ym}-01", f"{ym}-{last:02d}"


def _prev_next_month(month_str):
    year, month = int(month_str[:4]), int(month_str[5:7])
    prev_d = date(year - 1, 12, 1) if month == 1 else date(year, month - 1, 1)
    next_d = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return prev_d.strftime("%Y-%m"), next_d.strftime("%Y-%m")


def _ws_row(doc):
    rows = (doc.get("tables") or {}).get("workspaces") or []
    return rows[0] if rows else {}


def _ws_info(doc):
    row = _ws_row(doc)
    google_sub = row.get("google_sub") or doc.get("google_sub") or ""
    email = (row.get("email") or "").strip().lower()
    return {
        "id": doc["_id"],
        "business_name": row.get("business_name") or "",
        "display_name": row.get("business_name") or t("admin.unnamed"),
        "owner_name": row.get("owner_name") or "",
        "email": email,
        "google_sub": google_sub,
        "created_at": row.get("created_at"),
        "plan": row.get("plan") or "free",
        "channel": row.get("channel") or "none",
    }


def _blocked_emails(database):
    return {doc["_id"] for doc in database["blocked"].find({}, {"_id": 1})}


def _last_seen_map(database):
    seen = {}
    for doc in database["sessions"].find({}, {"workspace_id": 1, "last_seen_at": 1}):
        wid = doc.get("workspace_id")
        at = doc.get("last_seen_at") or 0
        if wid is not None and at > seen.get(wid, 0):
            seen[wid] = at
    return seen


def _ai_month_by_owner(database, month):
    stats = {}
    for doc in database["ai_calls"].find(
        {"month": month},
        {"owner_id": 1, "micro_usd": 1, "ok": 1, "seconds": 1},
    ):
        oid = doc.get("owner_id")
        if oid is None:
            continue
        entry = stats.setdefault(
            oid, {"calls": 0, "micro_usd": 0, "unknown_cost": 0, "failures": 0, "seconds": 0}
        )
        entry["calls"] += 1
        entry["seconds"] += doc.get("seconds") or 0
        if not doc.get("ok", True):
            entry["failures"] += 1
        cost = doc.get("micro_usd")
        if cost is None:
            entry["unknown_cost"] += 1
        else:
            entry["micro_usd"] += cost
    return stats


def _ai_summary_for_owner(database, owner_id, month=None):
    query = {"owner_id": owner_id}
    if month is not None:
        query["month"] = month
    out = {
        "calls": 0, "tokens": 0, "seconds": 0,
        "micro_usd": 0, "unknown_cost": 0, "failures": 0,
    }
    for doc in database["ai_calls"].find(query):
        out["calls"] += 1
        out["tokens"] += (doc.get("tokens_in") or 0) + (doc.get("tokens_out") or 0)
        out["seconds"] += doc.get("seconds") or 0
        if not doc.get("ok", True):
            out["failures"] += 1
        cost = doc.get("micro_usd")
        if cost is None:
            out["unknown_cost"] += 1
        else:
            out["micro_usd"] += cost
    return out


def _usage_module():
    try:
        from .helper import usage
    except ImportError:
        return None
    return usage


def _price_rows(usage_mod):
    if usage_mod is None:
        return []
    prices = getattr(usage_mod, "PRICES", {}) or {}
    rows = []
    for model, info in sorted(prices.items()):
        if not isinstance(info, dict):
            rows.append({
                "model": model,
                "rates": t("admin.none"),
                "source": t("admin.none"),
                "change": t("admin.ai_no_change"),
                "note": "",
            })
            continue
        rates = {
            k: v for k, v in info.items()
            if k in ("text_in", "audio_in", "text_out", "audio_out")
            and isinstance(v, (int, float))
        }
        source = info.get("source") or ""
        source_date = info.get("source_date") or ""
        change = info.get("changes") or []
        note_parts = []
        if info.get("notes"):
            note_parts.append(str(info["notes"]))
        for unknown_note in info.get("unknown_notes") or []:
            note_parts.append(str(unknown_note))
        rate_text = ", ".join(f"{k.replace('_', ' ')}: ${v:.2f}" for k, v in rates.items())
        source_text = " ".join(part for part in (source, source_date) if part).strip()
        change_parts = []
        for entry in change:
            if isinstance(entry, dict):
                when = entry.get("from") or ""
                vals = ", ".join(
                    f"{k.replace('_', ' ')}: ${v:.2f}"
                    for k, v in entry.items()
                    if k != "from" and isinstance(v, (int, float))
                )
                change_parts.append(f"{when}: {vals}" if when and vals else (when or vals))
            else:
                change_parts.append(str(entry))
        change_text = "; ".join(part for part in change_parts if part)
        rows.append({
            "model": model,
            "rates": rate_text or t("admin.none"),
            "source": source_text or t("admin.none"),
            "change": change_text or t("admin.ai_no_change"),
            "note": " ".join(note_parts),
        })
    return rows


def _log_start(database, owner_id, route, endpoint=None):
    """Write the 'started' audit record before any change. Failures stop the change."""
    who = auth.who()
    entry = {
        "at": clock.now(),
        "email": (who or {}).get("email") or "",
        "owner_id": owner_id,
        "route": route,
        "endpoint": endpoint,
        "status": "started",
        "changes": [],
    }
    return database["admin_log"].insert_one(entry).inserted_id


def _log_finish(database, log_id, before_tables, after_tables, http_status=None):
    """Complete the audit record with row-level diffs, or remove it if nothing changed."""
    changes = _diff_tables(before_tables, after_tables)
    if not changes:
        database["admin_log"].delete_one({"_id": log_id})
        return []
    update = {"status": "done", "changes": changes}
    if http_status is not None:
        update["http_status"] = http_status
    database["admin_log"].update_one({"_id": log_id}, {"$set": update})
    return changes


def _log_event(database, owner_id, route, endpoint=None, http_status=None):
    """Write a completed audit record with no row diff (enter, leave, export, print)."""
    who = auth.who()
    entry = {
        "at": clock.now(),
        "email": (who or {}).get("email") or "",
        "owner_id": owner_id,
        "route": route,
        "endpoint": endpoint,
        "status": "done",
        "changes": [],
    }
    if http_status is not None:
        entry["http_status"] = http_status
    return database["admin_log"].insert_one(entry).inserted_id


def scrub_workspace(owner_id, database=None):
    """Strip before/after row contents from admin_log entries for a deleted workspace.

    Keeps time (at), operator (email), route, endpoint, status and each change's table.
    """
    database = database if database is not None else db.mongo()
    for doc in database["admin_log"].find({"owner_id": owner_id}):
        changes = doc.get("changes") or []
        if not changes:
            continue
        stripped = [{"table": ch.get("table")} for ch in changes]
        database["admin_log"].update_one(
            {"_id": doc["_id"]},
            {"$set": {"changes": stripped, "scrubbed": True}},
        )


def _operator_actor():
    if g.get("acting"):
        return True
    if hasattr(auth, "who"):
        who = auth.who()
        return bool(who and who.get("acting"))
    return False


def log_access(response=None):
    """Log export or print page access while acting."""
    if not _operator_actor():
        return response
    endpoint = request.endpoint or ""
    if request.method != "GET" or endpoint not in LOGGED_GET_ENDPOINTS:
        return response
    owner_id = g.store.workspace_id if "store" in g else (auth.who() or {}).get("owner_id")
    if owner_id is None:
        return response
    status = response.status_code if response is not None else None
    _log_event(db.mongo(), owner_id, request.path, endpoint, http_status=status)
    return response


@bp.after_app_request
def _log_acting_read(response):
    return log_access(response)


# ---- acting-mode hooks called by app/__init__.py ---------------------------

def before_change():
    """Called before every POST while g.acting (except admin.* endpoints)."""
    if not _operator_actor():
        return
    database = db.mongo()
    owner_id = g.store.workspace_id if "store" in g else (auth.who() or {}).get("owner_id")
    if owner_id is None:
        return
    doc = database["workspaces"].find_one({"_id": owner_id}, {"tables": 1})
    before_tables = copy.deepcopy((doc or {}).get("tables") or {})
    log_id = _log_start(database, owner_id, request.path, request.endpoint)
    g._admin_log_id = log_id
    g._admin_log_owner = owner_id
    g._admin_log_before = before_tables


def after_change(response):
    """Called after every POST while g.acting (except admin.* endpoints)."""
    log_id = g.pop("_admin_log_id", None)
    owner_id = g.pop("_admin_log_owner", None)
    before_tables = g.pop("_admin_log_before", None)
    if log_id is None:
        return response
    database = db.mongo()
    doc = database["workspaces"].find_one({"_id": owner_id}, {"tables": 1})
    after_tables = (doc or {}).get("tables") or {}
    _log_finish(database, log_id, before_tables, after_tables, response.status_code)
    return response


# ---- views -----------------------------------------------------------------

def _load_owner_doc(database, owner_id):
    doc = database["workspaces"].find_one({"_id": owner_id})
    if doc is None:
        abort(404)
    return doc


@bp.get("/")
@bp.get("")
def index():
    database = db.mongo()
    q = (request.args.get("q") or "").strip()
    q_low = q.lower()
    month = _current_month()
    blocked = _blocked_emails(database)
    last_seen = _last_seen_map(database)
    ai_stats = _ai_month_by_owner(database, month)

    docs = list(database["workspaces"].find({}).sort("_id", 1))
    all_people = []
    for doc in docs:
        info = _ws_info(doc)
        ai = ai_stats.get(info["id"], {"calls": 0, "micro_usd": 0, "unknown_cost": 0})
        person = {
            **info,
            "last_seen_at": last_seen.get(info["id"]),
            "blocked": bool(info["email"] and info["email"] in blocked),
            "calls": ai["calls"],
            "micro_usd": ai["micro_usd"],
            "unknown_cost": ai["unknown_cost"],
        }
        if q_low:
            haystack = " ".join([
                str(info["id"]),
                info["email"],
                info["owner_name"],
                info["business_name"],
                info["google_sub"],
            ]).lower()
            if q_low not in haystack:
                continue
        all_people.append(person)

    return render_template(
        "admin/index.html",
        people=all_people,
        query=q,
        owners_count=len(docs),
        members_count=0,
        month=month,
        rate=_rate(),
        fmt_usd=_fmt_usd,
        fmt_inr=_fmt_inr,
    )


@bp.get("/owners/<int:owner_id>")
def owner(owner_id):
    database = db.mongo()
    doc = _load_owner_doc(database, owner_id)
    info = _ws_info(doc)
    tables = doc.get("tables") or {}
    blocked = bool(info["email"] and info["email"] in _blocked_emails(database))
    sessions_count = database["sessions"].count_documents({"workspace_id": owner_id})
    last_seen = _last_seen_map(database).get(owner_id)
    records = {name: len(tables.get(name) or []) for name in RECORD_TABLES}
    records["sessions"] = sessions_count
    month = _current_month()
    ai_month = _ai_summary_for_owner(database, owner_id, month=month)
    ai_all = _ai_summary_for_owner(database, owner_id, month=None)
    can_move = len(tables.get("projects") or []) >= 1 and len(tables.get("clients") or []) >= 2
    return render_template(
        "admin/owner.html",
        owner=info,
        blocked=blocked,
        last_seen_at=last_seen,
        records=records,
        month=month,
        ai_month=ai_month,
        ai_all=ai_all,
        can_move=can_move,
        rate=_rate(),
        fmt_usd=_fmt_usd,
        fmt_inr=_fmt_inr,
        fmt_minutes=_fmt_minutes,
    )


@bp.get("/ai")
def ai():
    month, first_day, last_day = _parse_month(request.args.get("month"))
    prev_month, next_month = _prev_next_month(month)
    usage_mod = _usage_module()
    report = usage_mod.report(first_day, last_day) if usage_mod is not None else None
    return render_template(
        "admin/ai.html",
        month=month,
        prev_month=prev_month,
        next_month=next_month,
        first_day=first_day,
        last_day=last_day,
        report=report,
        prices=_price_rows(usage_mod),
        rate=_rate(),
        fmt_usd=_fmt_usd,
        fmt_inr=_fmt_inr,
        fmt_minutes=_fmt_minutes,
    )


@bp.get("/log")
def log():
    database = db.mongo()
    raw_owner = (request.args.get("owner") or "").strip()
    query = {}
    filter_owner = ""
    if raw_owner.isdigit():
        filter_owner = raw_owner
        query["owner_id"] = int(raw_owner)
    entries = list(database["admin_log"].find(query).sort([("at", -1), ("_id", -1)]).limit(200))
    return render_template(
        "admin/log.html",
        entries=entries,
        filter_owner=filter_owner,
    )


# ---- acting mode: enter and leave ------------------------------------------

@bp.get("/owners/<int:owner_id>/enter")
def enter_confirm(owner_id):
    database = db.mongo()
    doc = _load_owner_doc(database, owner_id)
    info = _ws_info(doc)
    return render_template(
        "admin/confirm.html",
        head=t("admin.confirm_enter_head", name=info["display_name"]),
        body=t("admin.confirm_enter_body"),
        action=url_for("admin.enter", owner_id=owner_id),
        cancel_url=url_for("admin.owner", owner_id=owner_id),
        back_url=url_for("admin.owner", owner_id=owner_id),
        back_label=t("admin.back_owner"),
        fields={},
        danger=False,
    )


@bp.post("/owners/<int:owner_id>/enter")
def enter(owner_id):
    database = db.mongo()
    _load_owner_doc(database, owner_id)
    _log_event(database, owner_id, request.path, request.endpoint, http_status=303)
    auth.act_as(owner_id)
    return redirect(url_for("home.index"), 303)


@bp.post("/leave")
def leave():
    database = db.mongo()
    owner_id = (g.get("session") or {}).get("acting")
    if owner_id is None and hasattr(auth, "who"):
        who = auth.who() or {}
        if who.get("acting"):
            owner_id = who.get("owner_id")
    _log_event(database, owner_id, request.path, request.endpoint, http_status=303)
    auth.stop_acting()
    auth.flash("admin.flash_left")
    return redirect(url_for("admin.index"), 303)


# ---- block and unblock -----------------------------------------------------

@bp.get("/owners/<int:owner_id>/block")
def block_confirm(owner_id):
    database = db.mongo()
    doc = _load_owner_doc(database, owner_id)
    info = _ws_info(doc)
    if not info["email"]:
        return render_template(
            "admin/confirm.html",
            head=t("admin.action_block"),
            body=t("admin.error_no_email"),
            action=None,
            cancel_url=url_for("admin.owner", owner_id=owner_id),
            back_url=url_for("admin.owner", owner_id=owner_id),
            back_label=t("admin.back_owner"),
            fields={},
            danger=True,
        ), 400
    return render_template(
        "admin/confirm.html",
        head=t("admin.confirm_block_head", email=info["email"]),
        body=t("admin.confirm_block_body"),
        action=url_for("admin.block", owner_id=owner_id),
        cancel_url=url_for("admin.owner", owner_id=owner_id),
        back_url=url_for("admin.owner", owner_id=owner_id),
        back_label=t("admin.back_owner"),
        fields={},
        danger=True,
    )


@bp.post("/owners/<int:owner_id>/block")
def block(owner_id):
    database = db.mongo()
    doc = _load_owner_doc(database, owner_id)
    info = _ws_info(doc)
    if not info["email"]:
        abort(400)
    log_id = _log_start(database, owner_id, request.path, request.endpoint)
    sub = info["google_sub"] or None
    auth.set_blocked(info["email"], True, sub=sub)
    auth.end_all(owner_id, database=database)
    after_doc = {"_id": info["email"]}
    if sub:
        after_doc["sub"] = "[masked]"
    database["admin_log"].update_one(
        {"_id": log_id},
        {"$set": {
            "status": "done",
            "changes": [{"table": "blocked", "id": info["email"], "before": None, "after": after_doc}],
        }},
    )
    auth.flash("admin.flash_blocked")
    return redirect(url_for("admin.owner", owner_id=owner_id), 303)


@bp.get("/owners/<int:owner_id>/unblock")
def unblock_confirm(owner_id):
    database = db.mongo()
    doc = _load_owner_doc(database, owner_id)
    info = _ws_info(doc)
    if not info["email"]:
        return render_template(
            "admin/confirm.html",
            head=t("admin.action_unblock"),
            body=t("admin.error_no_email"),
            action=None,
            cancel_url=url_for("admin.owner", owner_id=owner_id),
            back_url=url_for("admin.owner", owner_id=owner_id),
            back_label=t("admin.back_owner"),
            fields={},
            danger=False,
        ), 400
    return render_template(
        "admin/confirm.html",
        head=t("admin.confirm_unblock_head", email=info["email"]),
        body=t("admin.confirm_unblock_body"),
        action=url_for("admin.unblock", owner_id=owner_id),
        cancel_url=url_for("admin.owner", owner_id=owner_id),
        back_url=url_for("admin.owner", owner_id=owner_id),
        back_label=t("admin.back_owner"),
        fields={},
        danger=False,
    )


@bp.post("/owners/<int:owner_id>/unblock")
def unblock(owner_id):
    database = db.mongo()
    doc = _load_owner_doc(database, owner_id)
    info = _ws_info(doc)
    if not info["email"]:
        abort(400)
    log_id = _log_start(database, owner_id, request.path, request.endpoint)
    auth.set_blocked(info["email"], False)
    database["admin_log"].update_one(
        {"_id": log_id},
        {"$set": {
            "status": "done",
            "changes": [{"table": "blocked", "id": info["email"], "before": {"_id": info["email"]}, "after": None}],
        }},
    )
    auth.flash("admin.flash_unblocked")
    return redirect(url_for("admin.owner", owner_id=owner_id), 303)


# ---- move project to another client in the same workspace ------------------

def _move_lookup(doc, project_id, client_id):
    tables = doc.get("tables") or {}
    projects = {p["id"]: p for p in (tables.get("projects") or [])}
    clients = {c["id"]: c for c in (tables.get("clients") or [])}
    project = projects.get(project_id)
    target = clients.get(client_id)
    source = clients.get(project["client_id"]) if project else None
    return project, source, target


@bp.get("/owners/<int:owner_id>/move-project")
def move_project(owner_id):
    database = db.mongo()
    doc = _load_owner_doc(database, owner_id)
    info = _ws_info(doc)
    tables = doc.get("tables") or {}
    projects = sorted(tables.get("projects") or [], key=lambda p: (p.get("title") or "").lower())
    clients = sorted(tables.get("clients") or [], key=lambda c: (c.get("name") or "").lower())
    clients_by_id = {c["id"]: c for c in clients}
    return render_template(
        "admin/move_project.html",
        owner=info,
        projects=projects,
        clients=clients,
        clients_by_id=clients_by_id,
        errors={},
        values={},
    )


@bp.post("/owners/<int:owner_id>/move-project")
def move_project_post(owner_id):
    database = db.mongo()
    doc = _load_owner_doc(database, owner_id)
    info = _ws_info(doc)
    tables = doc.get("tables") or {}
    projects_list = sorted(tables.get("projects") or [], key=lambda p: (p.get("title") or "").lower())
    clients_list = sorted(tables.get("clients") or [], key=lambda c: (c.get("name") or "").lower())
    clients_by_id = {c["id"]: c for c in clients_list}

    raw_pid = (request.form.get("project_id") or "").strip()
    raw_cid = (request.form.get("client_id") or "").strip()
    confirmed = request.form.get("confirm") == "yes"
    errors = {}
    project_id = int(raw_pid) if raw_pid.isdigit() else None
    client_id = int(raw_cid) if raw_cid.isdigit() else None
    project, source, target = _move_lookup(doc, project_id, client_id)
    if project is None:
        errors["project_id"] = "admin.error_project"
    if target is None:
        errors["client_id"] = "admin.error_client"
    if errors:
        return render_template(
            "admin/move_project.html",
            owner=info,
            projects=projects_list,
            clients=clients_list,
            clients_by_id=clients_by_id,
            errors=errors,
            values={"project_id": raw_pid, "client_id": raw_cid},
        ), 400

    if not confirmed:
        return render_template(
            "admin/confirm.html",
            head=t("admin.confirm_move_head", project=project["title"]),
            body=t(
                "admin.confirm_move_body",
                project=project["title"],
                source=source["name"] if source else str(project["client_id"]),
                target=target["name"],
                workspace=info["display_name"],
            ),
            action=url_for("admin.move_project_post", owner_id=owner_id),
            cancel_url=url_for("admin.owner", owner_id=owner_id),
            back_url=url_for("admin.move_project", owner_id=owner_id),
            back_label=t("admin.move_title"),
            fields={"project_id": str(project_id), "client_id": str(client_id), "confirm": "yes"},
            danger=False,
        )

    if project["client_id"] == client_id:
        auth.flash("admin.flash_move_same")
        return redirect(url_for("admin.owner", owner_id=owner_id), 303)

    before_tables = copy.deepcopy(tables)
    log_id = _log_start(database, owner_id, request.path, request.endpoint)
    with db.tx(owner_id, database=database) as conn:
        current = conn.execute(
            "SELECT client_id FROM projects WHERE id=? AND workspace_id=?",
            (project_id, owner_id),
        ).fetchone()
        if current is None:
            abort(404)
        exists = conn.execute(
            "SELECT 1 FROM clients WHERE id=? AND workspace_id=?",
            (client_id, owner_id),
        ).fetchone()
        if exists is None:
            abort(400)
        if current["client_id"] != client_id:
            conn.execute(
                "UPDATE projects SET client_id=? WHERE id=? AND workspace_id=?",
                (client_id, project_id, owner_id),
            )
    after_doc = database["workspaces"].find_one({"_id": owner_id}, {"tables": 1})
    _log_finish(database, log_id, before_tables, (after_doc or {}).get("tables") or {}, 303)
    auth.flash("admin.flash_moved")
    return redirect(url_for("admin.owner", owner_id=owner_id), 303)


# ---- give workspace to another Google account ------------------------------

def _find_target_by_email(database, email, source_owner_id):
    """Find a workspace document whose owner last signed in with email."""
    matches = []
    for doc in database["workspaces"].find({"tables.workspaces.email": email}):
        matches.append(doc)
    if not matches:
        for doc in database["workspaces"].find({}):
            if _ws_info(doc)["email"] == email:
                matches.append(doc)
    if not matches:
        return None
    # Prefer a match other than the source workspace if both exist.
    for doc in matches:
        if doc["_id"] != source_owner_id:
            return doc
    return matches[0]


def _workspace_has_data(doc):
    tables = doc.get("tables") or {}
    return bool(tables.get("clients") or tables.get("projects"))


@bp.get("/owners/<int:owner_id>/transfer")
def transfer(owner_id):
    database = db.mongo()
    doc = _load_owner_doc(database, owner_id)
    info = _ws_info(doc)
    return render_template(
        "admin/transfer.html",
        owner=info,
        errors={},
        values={},
    )


@bp.post("/owners/<int:owner_id>/transfer")
def transfer_post(owner_id):
    database = db.mongo()
    doc = _load_owner_doc(database, owner_id)
    info = _ws_info(doc)
    raw_email = (request.form.get("email") or "").strip().lower()
    confirmed = request.form.get("confirm") == "yes"

    if not raw_email or not EMAIL_RE.match(raw_email):
        return render_template(
            "admin/transfer.html",
            owner=info,
            errors={"email": "admin.error_transfer_email"},
            values={"email": raw_email},
        ), 400

    if info["email"] and info["email"] == raw_email:
        auth.flash("admin.flash_transfer_same")
        return redirect(url_for("admin.owner", owner_id=owner_id), 303)

    target_doc = _find_target_by_email(database, raw_email, owner_id)
    if target_doc is None:
        return render_template(
            "admin/transfer.html",
            owner=info,
            errors={"email": "admin.error_transfer_missing"},
            values={"email": raw_email},
        ), 400

    target_info = _ws_info(target_doc)
    target_wid = target_info["id"]
    if target_wid != owner_id and _workspace_has_data(target_doc):
        return render_template(
            "admin/transfer.html",
            owner=info,
            errors={"email": "admin.error_transfer_busy"},
            values={"email": raw_email},
        ), 409

    if not confirmed:
        return render_template(
            "admin/confirm.html",
            head=t("admin.confirm_transfer_head", workspace=info["display_name"], target_email=raw_email),
            body=t(
                "admin.confirm_transfer_body",
                workspace=info["display_name"],
                id=owner_id,
                old_email=info["email"] or t("admin.no_email"),
                target_email=raw_email,
                target_name=target_info["owner_name"] or t("admin.no_name"),
            ),
            action=url_for("admin.transfer_post", owner_id=owner_id),
            cancel_url=url_for("admin.owner", owner_id=owner_id),
            back_url=url_for("admin.transfer", owner_id=owner_id),
            back_label=t("admin.transfer_title"),
            fields={"email": raw_email, "confirm": "yes"},
            danger=True,
        )

    before_tables = copy.deepcopy(doc.get("tables") or {})
    log_id = _log_start(database, owner_id, request.path, request.endpoint)
    target_sub = target_info["google_sub"]

    # Free the unique google_sub from the empty target placeholder first,
    # then assign it to this workspace, then remove the empty placeholder.
    # Running again after a partial failure completes cleanly.
    if target_wid != owner_id:
        parked_sub = f"released:{target_wid}:{target_sub}"
        parked_email = f"released:{target_wid}:{raw_email}"
        with db.tx(target_wid, database=database) as tconn:
            tconn.execute(
                "UPDATE workspaces SET google_sub=?, email=? WHERE id=?",
                (parked_sub, parked_email, target_wid),
            )
        auth.end_all(target_wid, database=database)

    with db.tx(owner_id, database=database) as conn:
        cur = conn.execute(
            "UPDATE workspaces SET google_sub=?, email=?, owner_name=? WHERE id=?",
            (target_sub, raw_email, target_info["owner_name"], owner_id),
        )
        if cur.rowcount == 0:
            abort(404)

    if target_wid != owner_id:
        with db.tx(target_wid, database=database) as tconn:
            tconn.execute("DELETE FROM workspaces WHERE id=?", (target_wid,))

    auth.end_all(owner_id, database=database)
    after_doc = database["workspaces"].find_one({"_id": owner_id}, {"tables": 1})
    _log_finish(database, log_id, before_tables, (after_doc or {}).get("tables") or {}, 303)
    auth.flash("admin.flash_transferred")
    return redirect(url_for("admin.owner", owner_id=owner_id), 303)
