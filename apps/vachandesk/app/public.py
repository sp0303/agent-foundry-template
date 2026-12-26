"""Pages anyone can see: landing, privacy, sign-up, sign-in, recovery, health."""
import os

from flask import Blueprint, abort, current_app, g, redirect, render_template, request, url_for

from . import auth, db, forms

bp = Blueprint("public", __name__)


def safe_next(value):
    if value and value.startswith("/") and not value.startswith("//") and "\\" not in value \
            and all(ord(c) >= 32 and ord(c) != 127 for c in value):
        return value
    return None


@bp.get("/healthz")
def healthz():
    try:
        conn = db.get()
        conn.execute("SELECT 1")
        ok = db.version(conn) == db.latest_version() \
            and os.access(current_app.config["DATA_DIR"], os.W_OK)
    except Exception:
        ok = False
    return ({"status": "ok"}, 200) if ok else ({"status": "unavailable"}, 503)


@bp.get("/welcome")
def welcome():
    return render_template("landing.html")


@bp.get("/privacy")
def privacy():
    return render_template("privacy.html")


@bp.get("/goodbye")
def goodbye():
    return render_template("goodbye.html")


@bp.route("/signup", methods=["GET", "POST"])
def signup():
    needs_code = not current_app.config["OPEN_SIGNUP"]
    if request.method == "GET":
        return render_template("signup.html", needs_code=needs_code, errors={},
                               values={"code": request.args.get("code", "")})
    auth.signup_attempt()
    form = forms.Form(request.form)
    login_name = forms.clean(form.raw("login_name")).lower()
    password = form.raw("password")
    code = forms.clean(form.raw("code"))
    if not auth.LOGIN_NAME.fullmatch(login_name):
        form.error("login_name", "error.login_name.format")
    problem = auth.password_problem(password, login_name)
    if problem:
        form.error("password", problem)
    channel = auth.channel_for(code)
    if channel is None:
        if needs_code:
            form.error("code", "error.code")
        channel = "none"
    created = None
    if not form.errors:
        created = auth.create_workspace(login_name, password, channel)
        if created is None:
            form.error("login_name", "error.login_name.taken")
    if form.errors:
        return render_template("signup.html", needs_code=needs_code, errors=form.errors,
                               values={"login_name": login_name, "code": code}), 400
    workspace_id, recovery = created
    response = current_app.make_response(render_template(
        "code.html", code=recovery, then=url_for("settings.setup")))
    auth.start_session(response, workspace_id)
    return response


@bp.route("/login", methods=["GET", "POST"])
def login():
    next_path = safe_next(request.values.get("next"))
    if request.method == "GET":
        return render_template("login.html", errors={}, values={}, next_path=next_path)
    login_name = forms.clean(request.form.get("login_name", "")).lower()
    password = request.form.get("password", "")
    attempt = auth.secret_attempt(login_name)
    workspace_id = auth.check_login(login_name, password) if len(password) <= 128 else None
    if workspace_id is None:
        return render_template("login.html", errors={"login_name": "error.login"},
                               values={"login_name": login_name}, next_path=next_path), 400
    auth.forget(attempt)
    response = redirect(request.script_root + (next_path or "/"), 303)
    auth.start_session(response, workspace_id)
    return response


@bp.route("/recover", methods=["GET", "POST"])
def recover():
    if request.method == "GET":
        return render_template("recover.html", errors={}, values={})
    login_name = forms.clean(request.form.get("login_name", "")).lower()
    password = request.form.get("password", "")
    attempt = auth.secret_attempt(login_name)
    values = {"login_name": login_name}
    problem = auth.password_problem(password, login_name)
    if problem:
        auth.forget(attempt)  # nothing was guessed
        return render_template("recover.html", errors={"password": problem}, values=values), 400
    result = auth.recover(login_name, request.form.get("code", "")[:64], password)
    if result is None:
        return render_template("recover.html", errors={"code": "error.recover"},
                               values=values), 400
    auth.forget(attempt)
    workspace_id, code = result
    response = current_app.make_response(render_template(
        "code.html", code=code, then=url_for("home.index")))
    auth.start_session(response, workspace_id)
    return response
