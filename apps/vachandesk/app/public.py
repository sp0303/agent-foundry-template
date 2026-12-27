"""Pages anyone can see: landing, privacy, sign-in, goodbye, health."""
import os

from flask import Blueprint, current_app, g, redirect, render_template, request, url_for

from . import auth, db, forms, google

bp = Blueprint("public", __name__)


def safe_next(value):
    if value and value.startswith("/") and not value.startswith("//") and "\\" not in value \
            and all(ord(c) >= 32 and ord(c) != 127 for c in value):
        return value
    return None


@bp.get("/healthz")
def healthz():
    ok = db.healthy() and os.access(current_app.config["DATA_DIR"], os.W_OK)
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


@bp.get("/signup")
def signup():
    code = request.args.get("code", "")
    if code:
        return redirect(url_for("public.login", code=code), 303)
    return redirect(url_for("public.login"), 303)


def _login_page(next_path, code, errors, status=200, state=None):
    client_id = current_app.config["GOOGLE_CLIENT_ID"]
    needs_code = not current_app.config["OPEN_SIGNUP"]
    if not client_id:
        nonce = ""
        state = "unconfigured"
    else:
        nonce = auth.issue_nonce()
    return render_template(
        "login.html",
        client_id=client_id,
        nonce=nonce,
        next_path=next_path,
        code=code,
        needs_code=needs_code,
        errors=errors,
        state=state,
    ), status


@bp.route("/login", methods=["GET", "POST"])
def login():
    g.google_login = True
    next_path = safe_next(request.values.get("next"))
    code = forms.clean(request.values.get("code", ""))
    if request.method == "GET":
        return _login_page(next_path, code, {})
    auth.login_attempt()
    client_id = current_app.config["GOOGLE_CLIENT_ID"]
    if not client_id:
        return _login_page(next_path, code, {"google": "error.google.off"}, 400, "unconfigured")
    nonce = auth.take_nonce(request.form.get("nonce", ""))
    if not nonce:
        return _login_page(next_path, code, {"google": "error.google.refused"}, 400, "refused")
    credential = request.form.get("credential", "")
    try:
        profile = google.verify(credential, nonce)
    except google.Refused:
        return _login_page(next_path, code, {"google": "error.google.refused"}, 400, "refused")
    if auth._is_blocked(profile["email"], sub=profile["sub"]):
        return _login_page(next_path, code, {"google": "error.google.refused"}, 403, "refused")
    channel = auth.channel_for(code)
    response = redirect(request.script_root + (next_path or "/"), 303)
    wid = auth.sign_in(response, profile, channel)
    if wid is None:
        return _login_page(next_path, code, {"code": "error.code"}, 400, "code")
    return response
