"""Clients and the form for a new project."""
from flask import Blueprint, g, redirect, render_template, request, url_for

from . import auth, clock, forms, home, settings
from .db import tx
from .items import Refused

bp = Blueprint("clients", __name__)


def read_client(form, prefix=""):
    name_field = "client_name" if prefix else "name"
    values = {
        "name": form.text(name_field, required="error.client.name"),
        "contact": form.text("contact", required="error.client.contact"),
        "phone": form.phone("phone"),
    }
    if not prefix:
        values["email"] = form.email("email")
    return values


def read_project(form, title_field="title", price_field="agreed_price", full=True):
    values = {
        "title": form.text(title_field, required="error.project.title"),
        "agreed_paise": form.money(price_field, required="error.money"),
    }
    if full:
        values["included"] = form.long("included")
        values["not_included"] = form.long("not_included")
        values["delivery_date"] = form.delivery_date()
    return values


def new_client(store, values):
    """Inside the caller's transaction."""
    count = store.one("SELECT COUNT(*) AS n FROM clients WHERE workspace_id=:wid")["n"]
    if count >= settings.limits(store)["clients"]:
        raise Refused("error.plan.clients")
    return store.insert("clients", {**values, "created_at": clock.now()})


def new_project(store, client_id, values):
    """Inside the caller's transaction."""
    count = store.one("SELECT COUNT(*) AS n FROM projects WHERE workspace_id=:wid")["n"]
    if count >= settings.limits(store)["projects"]:
        raise Refused("error.plan.projects")
    return store.insert("projects", {
        **values, "client_id": client_id, "gst_mode": store.workspace()["gst_mode"],
        "created_at": clock.now()})


@bp.get("/clients")
def index():
    with tx(write=False):
        data = home.load(g.store)
    rows = []
    for client in sorted(data["clients"].values(), key=lambda c: c["name"].lower()):
        projects = [p for p in data["projects"] if p["client_id"] == client["id"]]
        rows.append({"client": client, "projects": len(projects),
                     "unbilled": sum(p["figures"]["unbilled"] for p in projects)})
    return render_template("clients.html", rows=rows)


def _client_form(client, values, errors, status=200):
    return render_template("client_form.html", client=client, values=values,
                           errors=errors), status


@bp.route("/clients/new", methods=["GET", "POST"])
def new():
    if request.method == "GET":
        return _client_form(None, {}, {})
    form = forms.Form(request.form)
    values = read_client(form)
    if form.errors:
        return _client_form(None, request.form, form.errors, 400)
    try:
        with tx():
            client_id = new_client(g.store, values)
    except Refused as refused:
        if not refused.over_limit:
            raise
        return _client_form(None, request.form, {"plan": refused.key}, refused.status)
    auth.flash("flash.client_saved")
    return redirect(url_for("clients.view", client_id=client_id), 303)


@bp.route("/clients/<int:client_id>/edit", methods=["GET", "POST"])
def edit(client_id):
    client = g.store.get("clients", client_id)
    if request.method == "GET":
        values = {**client, "phone": forms.phone_display(client["phone"])}
        return _client_form(client, values, {})
    form = forms.Form(request.form)
    values = read_client(form)
    if form.errors:
        return _client_form(client, request.form, form.errors, 400)
    with tx():
        g.store.update("clients", client_id, values)
    auth.flash("flash.client_saved")
    return redirect(url_for("clients.view", client_id=client_id), 303)


@bp.get("/clients/<int:client_id>")
def view(client_id):
    client = g.store.get("clients", client_id)
    with tx(write=False):
        data = home.load(g.store)
    projects = [p for p in data["projects"] if p["client_id"] == client_id]
    return render_template("client_view.html", client=client, projects=projects)


@bp.route("/clients/<int:client_id>/projects/new", methods=["GET", "POST"])
def project_new(client_id):
    client = g.store.get("clients", client_id)

    def page(values, errors, status=200):
        return render_template("project_form.html", client=client, project=None, locked=False,
                               values=values, errors=errors), status

    if request.method == "GET":
        return page({}, {})
    form = forms.Form(request.form)
    values = read_project(form)
    if form.errors:
        return page(request.form, form.errors, 400)
    try:
        with tx():
            project_id = new_project(g.store, client_id, values)
    except Refused as refused:
        if not refused.over_limit:
            raise
        return page(request.form, {"plan": refused.key}, refused.status)
    auth.flash("flash.project_saved")
    return redirect(url_for("projects.view", project_id=project_id), 303)
