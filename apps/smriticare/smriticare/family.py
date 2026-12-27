"""Members, invites, the plan, the family's download and its deletion."""
import csv
import fcntl
import io
import json
import logging
import os
import secrets
import shutil
import zipfile

from flask import Blueprint, abort, current_app, g, render_template, request, send_file, url_for

from . import auth, clock, db, files, helper
from .forms import Form, clean
from .people import person_count, plan_limits
from .text import t
from .web import go, owner_required, page, saved

bp = Blueprint("family", __name__)

# Every table with a family_id except invites and used_forms, plus the family itself.
EXPORT_TABLES = ("families", "users", "persons", "doctors", "visits", "medicines", "medicine_events",
                 "reports", "visit_reports", "questions", "follow_ups", "edits", "ai_consents", "ai_family_days", "slip_reads")
LEFT_OUT = ()
log = logging.getLogger("smriticare")


def _show(status=200, errors=None, values=None):
    family = g.store.family()
    limits = plan_limits(g.store)
    used = g.store.one("SELECT COALESCE(SUM(size_bytes),0) AS n FROM reports WHERE family_id=:fid")["n"]
    owner = g.user["role"] == "owner"
    invites = g.store.query("SELECT * FROM invites WHERE family_id=:fid AND used_at IS NULL AND expires_at>:now "
                            "ORDER BY id", {"now": clock.now()}) if owner else []
    return page("family.html", status, family=family, limits=limits, used=used, people=person_count(g.store),
                members=g.store.query("SELECT * FROM users WHERE family_id=:fid ORDER BY id"),
                invites=invites, owner=owner, errors=errors or {}, values=values or {})


@bp.get("/family")
def index():
    return _show()


@bp.post("/family/rename")
@owner_required
def rename():
    form = Form(request.form)
    name = form.text("family_name", required=True)
    if form.errors:
        return _show(400, form.errors, request.form)
    with g.store.tx():
        g.store.rename_family(name)
    return saved("flash.saved", "family.index")


@bp.post("/family/invites")
@owner_required
def invite():
    token = secrets.token_urlsafe(32)
    now = clock.now()
    with g.store.tx():
        g.store.insert("invites", token_hash=auth.digest(token), created_at=now,
                       expires_at=now + auth.INVITE_LIFE)
    path = url_for("auth.join", token=token)[len(request.script_root):]
    return page("invite_link.html", link=current_app.config["PUBLIC_URL"] + path,
                family=g.store.family())


@bp.post("/family/invites/<int:invite_id>/delete")
@owner_required
def withdraw(invite_id):
    g.store.get("invites", invite_id)
    with g.store.tx():
        removed = g.store.execute("DELETE FROM invites WHERE family_id=:fid AND id=:i AND used_at IS NULL",
                                  {"i": invite_id})
    if not removed:
        abort(409)
    return saved("flash.invite_withdrawn", "family.index")


def _member(user_id: int):
    member = g.store.get("users", user_id)
    if member["role"] == "owner":
        abort(409)
    return member


@bp.route("/family/members/<int:user_id>/remove", methods=["GET", "POST"])
@owner_required
def remove(user_id):
    member = _member(user_id)
    if request.method == "POST":
        family_id = g.store.family_id
        with g.store.tx():
            auth.end_user_sessions(user_id, family_id)
            g.store.delete("users", user_id)
        helper.forget(family_id, member["email"])
        return saved("flash.member_removed", "family.index")
    return page("member_remove.html", member=member)


# --- download everything ----------------------------------------------------

def _rows(table: str) -> list[dict]:
    if table == "families":
        return [dict(g.store.family())]
    order = "" if table in ("visit_reports", "edits", "ai_family_days") else " ORDER BY id"
    rows = g.store.query(f"SELECT * FROM {table} WHERE family_id=:fid{order}")
    return [{k: row[k] for k in row.keys() if k not in LEFT_OUT} for row in rows]


def _cell(value):
    """Stop a spreadsheet from running a typed value as a formula."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def _csv(columns: list, rows: list) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(columns)
    writer.writerows([[_cell(row[c]) for c in columns] for row in rows])
    return "﻿" + out.getvalue()


class NoRoom(Exception):
    """The export would take the free disk under MIN_FREE_MB."""


def write_export(path: str) -> None:
    data_dir = current_app.config["DATA_DIR"]
    with g.store.tx(write=False):  # one consistent view of the database
        data = {table: _rows(table) for table in EXPORT_TABLES}
        columns = {table: list(rows[0]) if rows else [] for table, rows in data.items()}
    # Rows appear twice (JSON and CSV); files hardly compress.
    needed = (sum(r["size_bytes"] for r in data["reports"])
              + 2 * len(json.dumps(data, ensure_ascii=False).encode("utf-8")))
    if shutil.disk_usage(data_dir).free - needed < current_app.config["MIN_FREE_MB"] * 1024 * 1024:
        raise NoRoom()
    names = {p["id"]: files.clean_name(p["name"]) for p in data["persons"]}
    missing = []
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("data.json", json.dumps(data, ensure_ascii=False, indent=1))
        for table, rows in data.items():
            archive.writestr(f"csv/{table}.csv", _csv(columns[table], rows))
        for report in data["reports"]:
            person = report["person_id"]
            extension = report["stored_name"].rsplit(".", 1)[-1]
            name = (f"reports/{names[person]}-{person}/"
                    f"{report['report_date']}-{files.clean_name(report['title'])}-{report['id']}.{extension}")
            source = files.path_for(data_dir, g.store.family_id, report["stored_name"])
            if os.path.isfile(source):
                archive.write(source, name)
            else:
                missing.append(name)
                log.warning("a report file is missing for family %s, report %s", g.store.family_id, report["id"])
        if missing:
            archive.writestr("MISSING.txt", t("export.missing") + "\n" + "\n".join(missing) + "\n")


def _lock_export():
    """One export per family at a time, across workers. Returns the held file, or None."""
    path = os.path.join(current_app.config["DATA_DIR"], "locks", f"export-{g.store.family_id}")
    handle = open(path, "ab")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    return handle


@bp.get("/family/export")
def export():
    lock = _lock_export()
    if lock is None:
        return render_template("error.html", message=t("error.export_busy"), status=429), 429
    path = os.path.join(current_app.config["DATA_DIR"], "tmp", f"export-{secrets.token_hex(16)}.zip")
    try:
        try:
            write_export(path)
            archive = open(path, "rb")
        finally:
            if os.path.exists(path):
                os.unlink(path)  # the open handle keeps the content until it has been sent
        name = f"smriticare-{clock.today().isoformat()}.zip"
        response = send_file(archive, mimetype="application/zip", as_attachment=True, download_name=name)
    except NoRoom:
        lock.close()
        return render_template("error.html", message=t("error.export_room"), status=507), 507
    except BaseException:
        lock.close()
        raise
    # Held until the last byte has gone, because the unlinked file uses disk until then.
    response.direct_passthrough = False
    response.call_on_close(lock.close)
    return response


# --- delete everything ------------------------------------------------------

def _delete_page(status=200, errors=None):
    g.google_page = True
    nonce = auth.issue_nonce()
    row = g.store.one(
        "SELECT (SELECT COUNT(*) FROM persons WHERE family_id=:fid) AS people, "
        "(SELECT COUNT(*) FROM medicines WHERE family_id=:fid) AS medicines, "
        "(SELECT COUNT(*) FROM visits WHERE family_id=:fid) AS visits, "
        "(SELECT COUNT(*) FROM reports WHERE family_id=:fid) AS reports, "
        "(SELECT COUNT(*) FROM users WHERE family_id=:fid) AS logins")
    return page("family_delete.html", status, family=g.store.family(), errors=errors or {},
                backup_days=current_app.config["BACKUP_DAYS"] + 1,
                nonce=nonce, google_client_id=current_app.config["GOOGLE_CLIENT_ID"], **dict(row))


@bp.route("/family/delete", methods=["GET", "POST"])
@owner_required
def delete():
    if g.get("acting"):
        abort(403)
    if request.method == "GET":
        return _delete_page()
    errors = {}
    if clean(request.form.get("family_name")) != g.store.family()["name"]:
        errors["family_name"] = t("family.error.name_mismatch")
    if not auth.fresh_google(request.form.get("credential", "")):
        errors["google"] = t("auth.error.google")
    if errors:
        return _delete_page(400, errors)
    family_id = g.store.family_id
    with g.store.tx():
        g.store.delete_family()
    helper.forget(family_id)
    from . import admin
    admin.strip_family_log(family_id)
    shutil.rmtree(os.path.join(current_app.config["DATA_DIR"], "uploads", str(family_id)), ignore_errors=True)
    g.store.checkpoint()
    g.clear_session_cookie = True
    g.session = None
    return go("public.goodbye")
