"""Business details, download and deletion."""
import contextlib
import fcntl
import logging
import os
import tempfile

from flask import (Blueprint, Response, current_app, g, redirect, render_template, request,
                   url_for)

from . import admin, auth, clock, export, forms, helper, items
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
    email = g.workspace.get("email") or g.session.get("email") or ""
    return render_template("settings.html", values=values, errors=errors, used=used,
                           limits=limits(store), plan=g.workspace["plan"],
                           email=email), status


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
    g.google_login = True
    client_id = current_app.config["GOOGLE_CLIENT_ID"]

    def page(errors, values, status=200):
        nonce = auth.issue_nonce() if client_id else ""
        return render_template("delete.html", errors=errors, values=values,
                               business=g.workspace["business_name"],
                               client_id=client_id, nonce=nonce), status

    if request.method == "GET":
        return page({}, {})
    typed = forms.clean(request.form.get("business_name", ""))
    credential = request.form.get("credential", "")
    errors = {}
    if typed != g.workspace["business_name"]:
        errors["business_name"] = "error.no_match"
    if not auth.fresh_google(credential):
        errors["google"] = "error.google.fresh"
    if errors:
        return page(errors, {"business_name": typed}, 400)
    wid = g.store.workspace_id
    with tx():
        g.store.delete_workspace()
    admin.scrub_workspace(wid)
    helper.forget(wid)
    with contextlib.suppress(FileNotFoundError):
        os.remove(export.lock_path(current_app.config["DATA_DIR"], wid))
    logging.getLogger("app.requests").info(
        '{"event": "workspace_deleted", "workspace": %d}' % wid)
    response = redirect(url_for("public.goodbye"), 303)
    auth.drop_cookie(response)
    return response


@bp.post("/logout")
def logout():
    auth.end_session(g.session)
    response = redirect(url_for("public.login"), 303)
    auth.drop_cookie(response)
    return response
