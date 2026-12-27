"""Business details, password, recovery code, download and deletion."""
import contextlib
import fcntl
import logging
import os
import tempfile

from flask import (Blueprint, Response, current_app, g, redirect, render_template, request,
                   url_for)

from . import auth, clock, drafting, export, forms, items
from .db import tx

bp = Blueprint("settings", __name__)


def limits(store):
    plans = current_app.config["PLANS"]
    plan = store.workspace()["plan"]
    if plan not in plans:
        logging.getLogger("app").warning("a workspace has an unknown plan; using free")
        plan = "free"
    return plans[plan]


def read_business(form):
    values = {
        "business_name": form.text("business_name", required="error.business"),
        "phone": form.phone("phone", required="error.phone"),
        "gstin": form.gstin("gstin"),
        "gst_mode": form.raw("gst_mode"),
    }
    if values["gst_mode"] not in ("excluding", "including"):
        form.error("gst_mode", "error.gst")
    return values


def save_business(store, values):
    """A new GST label reaches only projects where nothing has left draft."""
    with tx():
        store.update_workspace(values)
        fresh = store.query(
            "SELECT id FROM projects p WHERE workspace_id=:wid AND NOT EXISTS "
            "(SELECT 1 FROM items_now i WHERE i.project_id=p.id AND i.status<>'draft')")
        for project in fresh:
            store.update("projects", project["id"], {"gst_mode": values["gst_mode"]})
            items.relabel_drafts(store, project["id"], values["gst_mode"])


def _business_values(workspace):
    return {"business_name": workspace["business_name"] or "",
            "phone": forms.phone_display(workspace["phone"]),
            "gstin": workspace["gstin"] or "", "gst_mode": workspace["gst_mode"]}


@bp.route("/setup", methods=["GET", "POST"])
def setup():
    if request.method == "GET":
        return render_template("setup.html", values=_business_values(g.workspace), errors={})
    form = forms.Form(request.form)
    values = read_business(form)
    if form.errors:
        return render_template("setup.html", values=request.form, errors=form.errors), 400
    save_business(g.store, values)
    return redirect(url_for("home.index"), 303)


def _settings_page(values, errors, status=200):
    store = g.store
    used = {"clients": store.one("SELECT COUNT(*) AS n FROM clients WHERE workspace_id=:wid")["n"],
            "projects": store.one("SELECT COUNT(*) AS n FROM projects WHERE workspace_id=:wid")["n"],
            "extras": items.count_extras(store)}
    return render_template("settings.html", values=values, errors=errors, used=used,
                           limits=limits(store), plan=g.workspace["plan"],
                           login_name=g.workspace["login_name"],
                           ai_on=drafting.opted_in(store) if drafting.available() else None), status


@bp.route("/settings", methods=["GET", "POST"])
def index():
    if request.method == "GET":
        return _settings_page(_business_values(g.workspace), {})
    form = forms.Form(request.form)
    values = read_business(form)
    if form.errors:
        return _settings_page(request.form, form.errors, 400)
    save_business(g.store, values)
    auth.flash("flash.saved")
    return redirect(url_for("settings.index"), 303)


def _confirm_password(field="password"):
    """The hash the typed password matched, or None. Limited for this session."""
    attempt = auth.confirm_attempt(g.session)
    given = request.form.get(field, "")
    matched = auth.password_matches(g.store.workspace_id, given) if len(given) <= 128 else None
    if matched:
        auth.forget(attempt)
    return matched


@bp.route("/settings/password", methods=["GET", "POST"])
def password():
    def page(errors, status=200):
        return render_template("password.html", errors=errors), status

    if request.method == "GET":
        return page({})
    checked = _confirm_password("current")
    if not checked:
        return page({"current": "error.password.wrong"}, 400)
    fresh = request.form.get("password", "")
    problem = auth.password_problem(fresh, g.workspace["login_name"])
    if problem:
        return page({"password": problem}, 400)
    if not auth.change_password(g.session, fresh, checked):
        return page({"current": "error.password.wrong"}, 400)
    auth.flash("flash.password")
    return redirect(url_for("settings.index"), 303)


@bp.post("/settings/recovery-code")
def recovery_code():
    checked = _confirm_password("password")
    code = auth.replace_recovery_code(g.session, checked) if checked else None
    if not code:
        return _settings_page(_business_values(g.workspace),
                              {"code_password": "error.password.wrong"}, 400)
    return render_template("code.html", code=code, then=url_for("settings.index"))


@bp.get("/settings/export")
def download():
    data_dir = current_app.config["DATA_DIR"]
    # A file lock, so it holds across worker processes. It lasts until the response is sent.
    lock = open(export.lock_path(data_dir, g.store.workspace_id), "ab")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        raise items.Refused("error.export.busy", 429) from None
    out = tempfile.TemporaryFile(dir=data_dir)  # already unlinked; the system removes it
    try:
        with tx(write=False):
            export.archive(g.store, out)
        size = out.tell()
        out.seek(0)
    except BaseException:
        out.close()
        lock.close()
        raise
    name = f"my-data-{clock.today().isoformat()}.zip"
    response = Response(iter(lambda: out.read(65536), b""), mimetype="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{name}"',
                                 "Content-Length": str(size)})
    response.call_on_close(out.close)
    response.call_on_close(lock.close)
    return response


@bp.route("/settings/delete", methods=["GET", "POST"])
def delete():
    def page(errors, values, status=200):
        return render_template("delete.html", errors=errors, values=values,
                               business=g.workspace["business_name"]), status

    if request.method == "GET":
        return page({}, {})
    typed = forms.clean(request.form.get("business_name", ""))
    checked = _confirm_password("password")
    if typed != g.workspace["business_name"]:
        return page({"business_name": "error.no_match"}, {"business_name": typed}, 400)
    if not checked:
        return page({"password": "error.password.wrong"}, {"business_name": typed}, 400)
    with tx() as conn:
        if not auth.still_checked(conn, g.session, checked):
            return page({"password": "error.password.wrong"}, {"business_name": typed}, 400)
        g.store.delete_workspace()
    g.store.checkpoint()
    with contextlib.suppress(FileNotFoundError):
        os.remove(export.lock_path(current_app.config["DATA_DIR"], g.store.workspace_id))
    logging.getLogger("app.requests").info(
        '{"event": "workspace_deleted", "workspace": %d}' % g.store.workspace_id)
    response = redirect(url_for("public.goodbye"), 303)
    auth.drop_cookie(response)
    return response


@bp.post("/logout")
def logout():
    auth.end_session(g.session)
    response = redirect(url_for("public.login"), 303)
    auth.drop_cookie(response)
    return response
