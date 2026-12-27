"""Turning drafting on and off, pasting a message, and checking what came back."""
import secrets

from flask import Blueprint, abort, g, redirect, render_template, request, url_for

from . import auth, drafting, forms, items, projects, settings
from .db import tx

bp = Blueprint("pastes", __name__)

SETTINGS_PAGES = {"pastes.settings_page", "pastes.turn_off"}  # open before opting in
# What a refused or failed paste says.
PROBLEMS = {
    "daily": "ai.refused.daily", "monthly": "ai.refused.monthly", "busy": "ai.refused.busy",
    "room": "ai.refused.room", "timeout": "ai.failed.timeout", "unavailable": "ai.failed.draft",
    "refused": "ai.failed.draft", "bad_answer": "ai.failed.draft", "none": "ai.failed.none",
    "plan": "ai.failed.plan",
}


@bp.before_request
def only_when_on():
    if not drafting.available():
        abort(404)
    if request.endpoint not in SETTINGS_PAGES and not drafting.opted_in(g.store):
        abort(404)


@bp.app_context_processor
def helpers():
    def paste_offered():
        """A way to paste is shown only when drafting is on and there is a project for it."""
        return bool(g.get("store")) and drafting.ready(g.store) and bool(g.store.one(
            "SELECT id FROM projects WHERE workspace_id=:wid LIMIT 1"))

    return {"paste_offered": paste_offered, "trying_out": drafting.trying_out}


@bp.route("/settings/ai", methods=["GET", "POST"], endpoint="settings_page")
def settings_page():
    store = g.store

    def page(status=200, changed=False):
        row = drafting.consent(store)
        on = drafting.opted_in(store)
        return render_template(
            "ai_settings.html", on=on, changed=changed or (bool(row) and not on),
            off=request.args.get("off") == "1", points=drafting.notice(),
            version=drafting.version()), status

    if request.method == "GET":
        return page()
    auth.consent_attempt(store.workspace_id)
    if not drafting.turn_on(store, request.form.get("version", "")):
        return page(409, changed=True)
    auth.flash("flash.ai_on")
    return redirect(url_for("pastes.settings_page"), 303)


@bp.post("/settings/ai/off")
def turn_off():
    drafting.turn_off(g.store)
    return redirect(url_for("pastes.settings_page", off=1), 303)


@bp.get("/paste")
def pick():
    rows = g.store.query(
        "SELECT p.id, p.title, c.name AS client FROM projects p JOIN clients c ON c.id=p.client_id "
        "WHERE p.workspace_id=:wid ORDER BY "
        "(SELECT MAX(i.id) FROM items_now i WHERE i.project_id=p.id) DESC, p.id DESC")
    if not rows:
        return redirect(url_for("extras.new"), 303)
    if len(rows) == 1:
        return redirect(url_for("pastes.new", project_id=rows[0]["id"]), 303)
    return render_template("paste_pick.html", projects=rows)


def _project(project_id):
    project = g.store.get("projects", project_id)
    return project, g.store.get("clients", project["client_id"])


@bp.route("/projects/<int:project_id>/paste", methods=["GET", "POST"])
def new(project_id):
    store = g.store
    project, client = _project(project_id)

    def page(text, errors, refused=None, status=200):
        return render_template(
            "paste_new.html", project=project, client=client, values={"message": text},
            errors=errors, refused=PROBLEMS.get(refused), form_key=secrets.token_hex(16)), status

    if request.method == "GET":
        return page("", {})
    text = forms.clean(request.form.get("message", ""), multiline=True)
    form_key = forms.clean(request.form.get("form_key", ""))[:64]
    if not form_key:
        abort(400)
    if not text:
        return page(text, {"message": "error.ai.paste"}, status=400)
    if len(text) > drafting.PASTE_MAX:
        return page(text, {"message": "error.ai.long"}, status=400)
    paste_id, problem = drafting.start(store, project_id, text, form_key)
    if paste_id is None:
        return page(text, {}, problem, 409)
    if problem is None:
        drafting.run(store, paste_id, project_id, text)
    return redirect(url_for("pastes.view", paste_id=paste_id), 303)


@bp.get("/pastes/<int:paste_id>")
def view(paste_id):
    store = g.store
    with tx(write=False):
        paste = drafting.paste(store, paste_id)
        project, client = _project(paste["project_id"])
        rows = drafting.drafts(store, paste_id)
        locked = projects.is_locked(items.rows(store, project["id"]))
        room = items.count_extras(store) < settings.limits(store)["extras"]
    return render_template(
        "paste.html", paste=paste, project=project, client=client, drafts=rows, locked=locked,
        room=room, scoped=bool((project["included"] or "").strip()
                               or (project["not_included"] or "").strip()),
        problem=PROBLEMS.get(paste["problem"]), values={"message": paste["text"] or ""},
        errors={}, form_key=secrets.token_hex(16))


@bp.post("/pastes/<int:paste_id>/delete")
def delete_text(paste_id):
    drafting.delete_text(g.store, paste_id)
    auth.flash("flash.ai_text_deleted")
    return redirect(url_for("pastes.view", paste_id=paste_id), 303)
