"""Super admin console: people, families, AI costs, operator mode and audit log."""
import calendar
import json
import re
from datetime import date

from flask import Blueprint, abort, g, redirect, render_template, request, url_for

from . import auth, clock, db
from .text import t

bp = Blueprint("admin", __name__, url_prefix="/admin")

INR_PER_USD = 84
PRICE_SOURCE_DATE = "27 Dec 2026"
MASKED_VALUE = "[masked]"
MOVING_PREFIX = "__moving__"
LOGGED_READ_ENDPOINTS = frozenset({
    "family.export",
    "visits.brief",
    "visits.calendar_file",
    "follow_ups.calendar_file",
    "reports.file",
})
SENSITIVE_FIELDS = frozenset({
    "google_sub",
    "token_hash",
    "csrf_token",
    "link_hash",
    "invite_hash",
    "session_token",
})
RECORD_TABLES = (
    "persons",
    "visits",
    "medicines",
    "reports",
    "questions",
    "follow_ups",
    "doctors",
)


def _is_sensitive_key(key: str) -> bool:
    low = key.lower()
    return (
        low in SENSITIVE_FIELDS
        or low.endswith("_hash")
        or low.endswith("_token")
        or "token_hash" in low
    )


def _mask_row(row):
    if not isinstance(row, dict):
        return row
    return {
        k: (MASKED_VALUE if _is_sensitive_key(k) and v is not None else v)
        for k, v in row.items()
    }


def _mask_doc(doc):
    if not doc:
        return None
    tables = doc.get("tables") or {}
    return {
        "_id": doc.get("_id"),
        "tables": {
            table: [_mask_row(r) for r in rows]
            for table, rows in tables.items()
        },
    }


def _row_key(table: str, row: dict) -> str:
    if "id" in row and row["id"] is not None:
        return str(row["id"])
    if table == "visit_reports":
        return f"{row.get('visit_id')}:{row.get('report_id')}"
    if table == "used_forms":
        return f"{row.get('family_id')}:{row.get('key')}"
    return json.dumps(row, sort_keys=True, default=str)


def _diff_docs(before: dict | None, after: dict | None) -> list[dict]:
    """Compare two masked family documents table by table and row by row."""
    b_tables = (before or {}).get("tables") or {}
    a_tables = (after or {}).get("tables") or {}
    changes = []
    for table in sorted(set(b_tables) | set(a_tables)):
        b_rows = {_row_key(table, r): r for r in b_tables.get(table) or []}
        a_rows = {_row_key(table, r): r for r in a_tables.get(table) or []}
        for key in sorted(set(b_rows) | set(a_rows)):
            old = b_rows.get(key)
            new = a_rows.get(key)
            if old != new:
                changes.append({
                    "table": table,
                    "id": key,
                    "before": old,
                    "after": new,
                })
    return changes


def _user_email(user: dict) -> str:
    return (user.get("email") or "").strip().lower()


def _blocked_emails(database) -> set[str]:
    return {doc["_id"] for doc in database["blocked"].find({}, {"_id": 1})}


def _month_bounds(month_str: str | None) -> tuple[str, str, str]:
    today = clock.today()
    if month_str and re.fullmatch(r"\d{4}-\d{2}", month_str):
        year, month = int(month_str[:4]), int(month_str[5:7])
        if 1 <= month <= 12:
            last_day = calendar.monthrange(year, month)[1]
            return (
                f"{year:04d}-{month:02d}",
                f"{year:04d}-{month:02d}-01",
                f"{year:04d}-{month:02d}-{last_day:02d}",
            )
    year, month = today.year, today.month
    last_day = calendar.monthrange(year, month)[1]
    return (
        f"{year:04d}-{month:02d}",
        f"{year:04d}-{month:02d}-01",
        f"{year:04d}-{month:02d}-{last_day:02d}",
    )


def _usage_by_email(database, month: str) -> dict[str, dict]:
    """Aggregate monthly AI calls and micro_usd per email."""
    out: dict[str, dict] = {}
    cursor = database["ai_calls"].find(
        {"month": month},
        {"email": 1, "micro_usd": 1, "seconds": 1, "ok": 1},
    )
    for doc in cursor:
        email = (doc.get("email") or "").lower()
        row = out.setdefault(email, {"calls": 0, "micro_usd": 0, "unknown": 0, "seconds": 0.0, "failures": 0})
        row["calls"] += 1
        cost = doc.get("micro_usd")
        if cost is None:
            row["unknown"] += 1
        else:
            row["micro_usd"] += int(cost)
        row["seconds"] += float(doc.get("seconds") or 0)
        if not doc.get("ok", True):
            row["failures"] += 1
    return out


def _usage_for_owner(database, owner_id: int, month: str) -> dict:
    """Aggregate monthly AI calls for one family."""
    total = {"calls": 0, "micro_usd": 0, "unknown": 0, "seconds": 0.0, "failures": 0}
    cursor = database["ai_calls"].find(
        {"month": month, "owner_id": owner_id},
        {"micro_usd": 1, "seconds": 1, "ok": 1},
    )
    for doc in cursor:
        total["calls"] += 1
        cost = doc.get("micro_usd")
        if cost is None:
            total["unknown"] += 1
        else:
            total["micro_usd"] += int(cost)
        total["seconds"] += float(doc.get("seconds") or 0)
        if not doc.get("ok", True):
            total["failures"] += 1
    return total


def _last_seen_map(database) -> dict[tuple[int, int], int]:
    """Map (family_id, user_id) -> latest session last_seen_at."""
    out: dict[tuple[int, int], int] = {}
    for sess in database["sessions"].find({}, {"family_id": 1, "user_id": 1, "last_seen_at": 1}):
        key = (sess.get("family_id"), sess.get("user_id"))
        at = sess.get("last_seen_at") or 0
        if at > out.get(key, 0):
            out[key] = at
    return out


def _usd(micro_usd: int | None) -> str:
    if micro_usd is None:
        return "-"
    return f"${micro_usd / 1_000_000:.4f}"


def _inr(micro_usd: int | None) -> str:
    if micro_usd is None:
        return "-"
    return f"₹{(micro_usd / 1_000_000) * INR_PER_USD:.2f}"


def _family_name(doc: dict | None, fallback: int) -> str:
    families = ((doc or {}).get("tables") or {}).get("families") or []
    if families:
        return families[0].get("name") or f"Family {fallback}"
    return f"Family {fallback}"


def _record_admin_action(database, owner_id: int | None, route: str, changes: list[dict], state: str = "done") -> object:
    who = auth.who() or {}
    return database["admin_log"].insert_one({
        "at": clock.now(),
        "email": who.get("email") or "",
        "owner_id": owner_id,
        "route": route,
        "state": state,
        "changes": changes,
    }).inserted_id


def strip_family_log(owner_id: int, database=None) -> None:
    """Remove before/after row contents from a deleted family's admin_log entries,
    keeping time, operator, route and table names."""
    database = database if database is not None else db.mongo()
    col = database["admin_log"]
    for entry in col.find({"owner_id": owner_id, "changes.0": {"$exists": True}}, {"_id": 1, "changes": 1}):
        stripped = [
            {"table": c.get("table")}
            for c in (entry.get("changes") or [])
            if isinstance(c, dict)
        ]
        col.update_one({"_id": entry["_id"]}, {"$set": {"changes": stripped}})


@bp.after_app_request
def _log_acting_read(response):
    if g.get("acting") and request.method == "GET" and request.endpoint in LOGGED_READ_ENDPOINTS:
        who = auth.who() or {}
        db.mongo()["admin_log"].insert_one({
            "at": clock.now(),
            "email": who.get("email") or "",
            "owner_id": who.get("owner_id"),
            "route": request.url_rule.rule if request.url_rule else request.path,
            "state": "done",
            "status": response.status_code,
            "changes": [],
        })
    return response


def _end_member_sessions(database, family_id: int, user_id: int, email: str) -> None:
    database["sessions"].delete_many({"family_id": family_id, "user_id": user_id})
    if email:
        database["sessions"].delete_many({"email": email})


# --- hooks for operator mode (called by __init__.py) -----------------------

def before_change() -> None:
    """Write the 'started' audit record and snapshot the family doc before a POST."""
    who = auth.who()
    if not who or not who.get("acting"):
        return
    owner_id = who["owner_id"]
    database = db.mongo()
    doc = database["families"].find_one({"_id": owner_id})
    # Written first as "started": if the log write fails, let it raise so the change is stopped.
    result = database["admin_log"].insert_one({
        "at": clock.now(),
        "email": who.get("email") or "",
        "owner_id": owner_id,
        "route": request.url_rule.rule if request.url_rule else request.path,
        "state": "started",
        "changes": [],
    })
    g._admin_log_id = result.inserted_id
    g._admin_owner_id = owner_id
    g._admin_before = _mask_doc(doc)


def after_change(response):
    """Compare before/after family docs and finalize the audit record."""
    log_id = g.pop("_admin_log_id", None)
    before = g.pop("_admin_before", None)
    owner_id = g.pop("_admin_owner_id", None)
    if log_id is None:
        return response
    database = db.mongo()
    after = _mask_doc(database["families"].find_one({"_id": owner_id}))
    changes = _diff_docs(before, after)
    if changes:
        database["admin_log"].update_one(
            {"_id": log_id},
            {"$set": {"state": "done", "status": response.status_code, "changes": changes}},
        )
    else:
        database["admin_log"].delete_one({"_id": log_id})
    return response


# --- access gate -----------------------------------------------------------

@bp.before_request
def _require_admin():
    if not auth.is_admin():
        abort(404)


def _render(template: str, status: int = 200, **context):
    return render_template(
        template,
        usd=_usd,
        inr=_inr,
        inr_rate=INR_PER_USD,
        price_source_date=PRICE_SOURCE_DATE,
        **context,
    ), status


# --- pages -----------------------------------------------------------------

@bp.get("")
@bp.get("/")
def index():
    database = db.mongo()
    query = (request.args.get("q") or "").strip()
    q_low = query.casefold()
    month, _, _ = _month_bounds(None)
    usage_map = _usage_by_email(database, month)
    last_seen = _last_seen_map(database)
    blocked = _blocked_emails(database)

    people = []
    owners_count = 0
    members_count = 0
    for doc in database["families"].find({}).sort("_id", 1):
        owners_count += 1
        fid = doc["_id"]
        fname = _family_name(doc, fid)
        for user in (doc.get("tables") or {}).get("users") or []:
            members_count += 1
            email = _user_email(user)
            name = user.get("display_name") or ""
            if q_low and not (
                q_low in email.casefold()
                or q_low in name.casefold()
                or q_low in fname.casefold()
            ):
                continue
            stats = usage_map.get(email, {"calls": 0, "micro_usd": 0, "unknown": 0})
            seen = last_seen.get((fid, user.get("id"))) or user.get("last_seen_at")
            people.append({
                "email": email,
                "name": name,
                "owner_id": fid,
                "family_name": fname,
                "role": user.get("role") or "member",
                "created_at": user.get("created_at"),
                "last_seen_at": seen,
                "calls": stats["calls"],
                "micro_usd": stats["micro_usd"],
                "unknown": stats["unknown"],
                "blocked": email in blocked,
            })

    return _render(
        "admin/index.html",
        people=people,
        query=query,
        owners_count=owners_count,
        members_count=members_count,
        month=month,
        active_nav="people",
    )


@bp.get("/owners/<int:owner_id>")
def owner(owner_id):
    database = db.mongo()
    doc = database["families"].find_one({"_id": owner_id})
    if doc is None:
        abort(404)
    tables = doc.get("tables") or {}
    families_rows = tables.get("families") or [{}]
    family = families_rows[0]
    fname = family.get("name") or f"Family {owner_id}"
    blocked = _blocked_emails(database)
    last_seen = _last_seen_map(database)
    month, _, _ = _month_bounds(None)
    usage_map = _usage_by_email(database, month)

    now = clock.now()
    counts = {table: len(tables.get(table) or []) for table in RECORD_TABLES}
    counts["invites"] = sum(
        1 for inv in (tables.get("invites") or [])
        if inv.get("used_at") is None and (inv.get("expires_at") or 0) > now
    )

    users = []
    for user in tables.get("users") or []:
        email = _user_email(user)
        stats = usage_map.get(email, {"calls": 0, "micro_usd": 0, "unknown": 0})
        users.append({
            **user,
            "email": email,
            "blocked": email in blocked,
            "last_seen_at": last_seen.get((owner_id, user.get("id"))) or user.get("last_seen_at"),
            "calls": stats["calls"],
            "micro_usd": stats["micro_usd"],
        })

    other_families = [
        {"id": other["_id"], "name": _family_name(other, other["_id"])}
        for other in database["families"].find({"_id": {"$ne": owner_id}}, {"_id": 1, "tables.families": 1}).sort("_id", 1)
    ]

    return _render(
        "admin/owner.html",
        owner_id=owner_id,
        family=family,
        family_name=fname,
        users=users,
        counts=counts,
        ai_usage=_usage_for_owner(database, owner_id, month),
        month=month,
        other_families=other_families,
        active_nav="people",
    )


@bp.get("/ai")
def ai():
    from .helper import usage

    month, first_day, last_day = _month_bounds(request.args.get("month"))
    report = usage.report(first_day, last_day)
    prices = getattr(usage, "PRICES", {})
    return _render(
        "admin/ai.html",
        month=month,
        first_day=first_day,
        last_day=last_day,
        report=report,
        prices=prices,
        active_nav="ai",
    )


@bp.get("/log")
def log():
    database = db.mongo()
    raw_owner = (request.args.get("owner_id") or "").strip()
    flt = {}
    owner_filter = None
    if raw_owner.isdigit():
        owner_filter = int(raw_owner)
        flt["owner_id"] = owner_filter
    entries = list(database["admin_log"].find(flt).sort("at", -1).limit(200))
    family_names = {
        doc["_id"]: _family_name(doc, doc["_id"])
        for doc in database["families"].find({}, {"_id": 1, "tables.families": 1})
    }
    return _render(
        "admin/log.html",
        entries=entries,
        owner_filter=owner_filter,
        family_names=family_names,
        active_nav="log",
    )


# --- operator enter / leave ------------------------------------------------

@bp.route("/owners/<int:owner_id>/enter", methods=["GET", "POST"])
def enter(owner_id):
    database = db.mongo()
    doc = database["families"].find_one({"_id": owner_id}, {"_id": 1, "tables.families": 1})
    if doc is None:
        abort(404)
    fname = _family_name(doc, owner_id)
    if request.method == "POST":
        _record_admin_action(
            database,
            owner_id,
            request.url_rule.rule if request.url_rule else request.path,
            [],
        )
        auth.act_as(owner_id)
        return redirect(url_for("home.home"), 303)
    return _render(
        "admin/confirm.html",
        title=t("admin.confirm.enter_title", name=fname),
        text=t("admin.confirm.enter_text", name=fname),
        action_url=url_for("admin.enter", owner_id=owner_id),
        cancel_url=url_for("admin.owner", owner_id=owner_id),
        active_nav="people",
    )


@bp.post("/leave")
def leave():
    who = auth.who() or {}
    owner_id = who.get("owner_id") if who.get("acting") else (g.get("session") or {}).get("acting")
    _record_admin_action(
        db.mongo(),
        owner_id,
        request.url_rule.rule if request.url_rule else request.path,
        [],
    )
    auth.stop_acting()
    return redirect(url_for("admin.index"), 303)


# --- block / unblock -------------------------------------------------------

def _set_block(owner_id: int, blocked: bool):
    database = db.mongo()
    doc = database["families"].find_one({"_id": owner_id}, {"_id": 1, "tables.families": 1, "tables.users": 1})
    if doc is None:
        abort(404)
    email = (request.values.get("email") or "").strip().lower()
    if not email:
        abort(400)
    if request.method == "POST":
        auth.set_blocked(email, blocked)
        _record_admin_action(
            database,
            owner_id,
            request.url_rule.rule if request.url_rule else request.path,
            [{"table": "blocked", "id": email, "before": {"blocked": not blocked}, "after": {"blocked": blocked}}],
        )
        auth.set_flash("admin.flash.blocked" if blocked else "admin.flash.unblocked")
        return redirect(url_for("admin.owner", owner_id=owner_id), 303)
    title_key = "admin.confirm.block_title" if blocked else "admin.confirm.unblock_title"
    text_key = "admin.confirm.block_text" if blocked else "admin.confirm.unblock_text"
    return _render(
        "admin/confirm.html",
        title=t(title_key, email=email),
        text=t(text_key, email=email),
        action_url=url_for("admin.block" if blocked else "admin.unblock", owner_id=owner_id),
        cancel_url=url_for("admin.owner", owner_id=owner_id),
        hidden={"email": email},
        active_nav="people",
    )


@bp.route("/owners/<int:owner_id>/block", methods=["GET", "POST"])
def block(owner_id):
    return _set_block(owner_id, True)


@bp.route("/owners/<int:owner_id>/unblock", methods=["GET", "POST"])
def unblock(owner_id):
    return _set_block(owner_id, False)


# --- move member between families (safe, repeatable) -----------------------

def _find_user_in_doc(doc: dict | None, user_id: int) -> dict | None:
    for user in ((doc or {}).get("tables") or {}).get("users") or []:
        if user.get("id") == user_id:
            return user
    return None


def _move_member_account(database, source_id: int, target_id: int, user_id: int) -> dict:
    """Move a member account from source_id to target_id.

    Adds to target first (using a temporary google_sub if source still holds it,
    to respect the unique index on tables.users.google_sub), ends sessions,
    removes from source, then restores google_sub in target. Safe to re-run.
    """
    source_doc = database["families"].find_one({"_id": source_id})
    target_doc = database["families"].find_one({"_id": target_id})
    if source_doc is None or target_doc is None:
        raise ValueError("family_missing")
    if source_id == target_id:
        raise ValueError("same_family")

    user = _find_user_in_doc(source_doc, user_id)
    if user is None:
        # Already removed from source: finish restoring any temporary google_sub in target.
        prefix = f"{MOVING_PREFIX}{source_id}_{user_id}_"
        for tuser in (target_doc.get("tables") or {}).get("users") or []:
            tsub = tuser.get("google_sub") or ""
            if tsub.startswith(prefix):
                orig = tsub[len(prefix):]
                with db.tx(target_id, database=database) as conn:
                    conn.execute(
                        "UPDATE users SET google_sub=? WHERE family_id=? AND google_sub=?",
                        (orig, target_id, tsub),
                    )
        return {"already_moved": True, "email": "", "name": ""}

    if user.get("role") == "owner":
        raise ValueError("cannot_move_owner")

    orig_sub = user["google_sub"]
    temp_sub = f"{MOVING_PREFIX}{source_id}_{user_id}_{orig_sub}"
    email = _user_email(user)
    name = user.get("display_name") or email

    # Step 1: Add to target family first (idempotent check).
    with db.tx(target_id, database=database) as conn:
        existing = conn.execute(
            "SELECT id, google_sub FROM users WHERE family_id=? AND google_sub IN (?, ?)",
            (target_id, orig_sub, temp_sub),
        ).fetchone()
        if existing is None:
            conn.execute(
                "INSERT INTO users(family_id, google_sub, display_name, email, role, "
                "consent_version, consented_at, created_at) VALUES (?,?,?,?,?,?,?,?)",
                (
                    target_id, temp_sub, user["display_name"], user.get("email"),
                    "member", user["consent_version"], user["consented_at"], user["created_at"],
                ),
            )

    # Step 2: End all sessions for this user.
    _end_member_sessions(database, source_id, user_id, email)

    # Step 3: Remove from source family.
    with db.tx(source_id, database=database) as conn:
        conn.execute("DELETE FROM users WHERE id=? AND family_id=? AND role='member'", (user_id, source_id))

    # Step 4: Restore the original google_sub in target family.
    with db.tx(target_id, database=database) as conn:
        conn.execute(
            "UPDATE users SET google_sub=? WHERE family_id=? AND google_sub=?",
            (orig_sub, target_id, temp_sub),
        )

    return {"already_moved": False, "email": email, "name": name}


def _has_temp_move(doc: dict | None, source_id: int, user_id: int) -> bool:
    prefix = f"{MOVING_PREFIX}{source_id}_{user_id}_"
    for tuser in ((doc or {}).get("tables") or {}).get("users") or []:
        if (tuser.get("google_sub") or "").startswith(prefix):
            return True
    return False


@bp.route("/owners/<int:owner_id>/members/<int:user_id>/move", methods=["GET", "POST"])
def move_member(owner_id, user_id):
    database = db.mongo()
    source_doc = database["families"].find_one({"_id": owner_id})
    if source_doc is None:
        abort(404)
    user = _find_user_in_doc(source_doc, user_id)

    if request.method == "POST":
        raw_target = (request.form.get("target_family_id") or "").strip()
        if not raw_target.isdigit():
            if user is None:
                abort(404)
            auth.set_flash("admin.error.family_missing")
            return redirect(url_for("admin.owner", owner_id=owner_id), 303)
        target_id = int(raw_target)
        if user is None:
            target_doc = database["families"].find_one({"_id": target_id}, {"_id": 1, "tables.users": 1})
            if not _has_temp_move(target_doc, owner_id, user_id):
                abort(404)
        elif user.get("role") == "owner":
            auth.set_flash("admin.error.cannot_move_owner")
            return redirect(url_for("admin.owner", owner_id=owner_id), 303)

        route = request.url_rule.rule if request.url_rule else request.path
        log_id = _record_admin_action(database, owner_id, route, [], state="started")
        try:
            result = _move_member_account(database, owner_id, target_id, user_id)
        except ValueError as err:
            database["admin_log"].delete_one({"_id": log_id})
            auth.set_flash(f"admin.error.{err}")
            return redirect(url_for("admin.owner", owner_id=owner_id), 303)
        changes = []
        if not result.get("already_moved") or user is None:
            changes = [{
                "table": "users",
                "id": str(user_id),
                "before": {"family_id": owner_id, "google_sub": MASKED_VALUE},
                "after": {"family_id": target_id, "google_sub": MASKED_VALUE},
            }]
        database["admin_log"].update_one(
            {"_id": log_id},
            {"$set": {"state": "done", "changes": changes}},
        )
        auth.set_flash("admin.flash.moved")
        return redirect(url_for("admin.owner", owner_id=target_id), 303)

    if user is None:
        abort(404)
    if user.get("role") == "owner":
        auth.set_flash("admin.error.cannot_move_owner")
        return redirect(url_for("admin.owner", owner_id=owner_id), 303)

    source_name = _family_name(source_doc, owner_id)
    other_families = [
        {"id": doc["_id"], "name": _family_name(doc, doc["_id"])}
        for doc in database["families"].find({"_id": {"$ne": owner_id}}, {"_id": 1, "tables.families": 1}).sort("_id", 1)
    ]

    display = user.get("display_name") or _user_email(user)
    return _render(
        "admin/confirm.html",
        title=t("admin.confirm.move_title", name=display),
        text=t(
            "admin.confirm.move_text",
            name=display,
            email=_user_email(user),
            source=source_name,
        ),
        action_url=url_for("admin.move_member", owner_id=owner_id, user_id=user_id),
        cancel_url=url_for("admin.owner", owner_id=owner_id),
        select_name="target_family_id",
        select_label=t("admin.confirm.move_target"),
        select_options=[(f["id"], f"{f['name']} (#{f['id']})") for f in other_families],
        active_nav="people",
    )


# --- make a member the owner ----------------------------------------------

@bp.route("/owners/<int:owner_id>/members/<int:user_id>/make-owner", methods=["GET", "POST"])
def make_owner(owner_id, user_id):
    database = db.mongo()
    doc = database["families"].find_one({"_id": owner_id})
    if doc is None:
        abort(404)
    target = _find_user_in_doc(doc, user_id)
    if target is None:
        abort(404)
    if target.get("role") == "owner":
        auth.set_flash("admin.error.already_owner")
        return redirect(url_for("admin.owner", owner_id=owner_id), 303)

    users = (doc.get("tables") or {}).get("users") or []
    current_owner = next((u for u in users if u.get("role") == "owner"), None)
    fname = _family_name(doc, owner_id)

    if request.method == "POST":
        with db.tx(owner_id, database=database) as conn:
            old_owner_row = conn.execute(
                "SELECT id FROM users WHERE family_id=? AND role='owner'",
                (owner_id,),
            ).fetchone()
            target_row = conn.execute(
                "SELECT id, role FROM users WHERE family_id=? AND id=?",
                (owner_id, user_id),
            ).fetchone()
            if target_row is None:
                abort(404)
            if target_row["role"] == "owner":
                auth.set_flash("admin.error.already_owner")
                return redirect(url_for("admin.owner", owner_id=owner_id), 303)
            if old_owner_row is not None:
                conn.execute(
                    "UPDATE users SET role='member' WHERE id=? AND family_id=?",
                    (old_owner_row["id"], owner_id),
                )
            conn.execute(
                "UPDATE users SET role='owner' WHERE id=? AND family_id=?",
                (user_id, owner_id),
            )
            old_owner_id = old_owner_row["id"] if old_owner_row is not None else None

        _end_member_sessions(database, owner_id, user_id, _user_email(target))
        if old_owner_id is not None and current_owner is not None:
            _end_member_sessions(database, owner_id, old_owner_id, _user_email(current_owner))

        changes = [{
            "table": "users",
            "id": str(user_id),
            "before": {"role": "member"},
            "after": {"role": "owner"},
        }]
        if old_owner_id is not None:
            changes.append({
                "table": "users",
                "id": str(old_owner_id),
                "before": {"role": "owner"},
                "after": {"role": "member"},
            })
        _record_admin_action(
            database,
            owner_id,
            request.url_rule.rule if request.url_rule else request.path,
            changes,
        )
        auth.set_flash("admin.flash.owner_changed")
        return redirect(url_for("admin.owner", owner_id=owner_id), 303)

    target_display = target.get("display_name") or _user_email(target)
    current_display = (current_owner.get("display_name") or _user_email(current_owner)) if current_owner else "-"
    return _render(
        "admin/confirm.html",
        title=t(
            "admin.confirm.make_owner_title",
            name=target_display,
            family=fname,
        ),
        text=t(
            "admin.confirm.make_owner_text",
            name=target_display,
            family=fname,
            current=current_display,
        ),
        action_url=url_for("admin.make_owner", owner_id=owner_id, user_id=user_id),
        cancel_url=url_for("admin.owner", owner_id=owner_id),
        active_nav="people",
    )
