"""Get a clear yes before doing extra work."""
import json
import logging
import sys
import time
import traceback

from flask import Flask, g, redirect, render_template, request, url_for
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from . import auth, brand, clock, db, forms, money, store, views
from .config import load
from .items import Refused
from .text import t, tn

PUBLIC = {"static", "public.healthz", "public.welcome", "public.privacy", "public.signup",
          "public.login", "public.goodbye", "client.page", "client.approve",
          "client.decline", "client.question"}
NO_SETUP = {"settings.setup", "settings.logout"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; "
       "connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
CSP_GOOGLE = (
    "default-src 'none'; "
    "script-src 'self' https://accounts.google.com/gsi/client; "
    "style-src 'self' https://accounts.google.com/gsi/style; "
    "img-src 'self'; "
    "font-src 'self'; "
    "connect-src 'self' https://accounts.google.com/gsi/; "
    "frame-src https://accounts.google.com/gsi/; "
    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)
CSP_HELPER = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; "
    "connect-src 'self' wss://generativelanguage.googleapis.com; media-src blob:; "
    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)

request_log = logging.getLogger("app.requests")


def _setup_logging():
    if not request_log.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(message)s"))
        request_log.addHandler(handler)
        request_log.setLevel(logging.INFO)


class Prefix:
    """Serve under PUBLIC_URL's path, whether or not the proxy strips it."""

    def __init__(self, wsgi, prefix):
        self.wsgi = wsgi
        self.prefix = prefix

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        if path == self.prefix or path.startswith(self.prefix + "/"):
            environ["PATH_INFO"] = path[len(self.prefix):] or "/"
        environ["SCRIPT_NAME"] = self.prefix
        return self.wsgi(environ, start_response)


def _log_failure(error):
    """Type and places only. A message could carry something a person typed."""
    frames = traceback.extract_tb(error.__traceback__)
    request_log.error(json.dumps({
        "event": "error", "type": type(error).__name__,
        "stack": [f"{f.filename}:{f.lineno} {f.name}" for f in frames]}))


def _error_page(status, key=None):
    from . import client
    if status in (404, 410) and request.path.startswith("/c/"):
        gone = client.set_aside_at() if status == 410 else None
        return render_template("client_missing.html", cut=status == 410, set_aside_at=gone), status
    return render_template("error.html", status=status,
                           message_key=key or f"error.http.{status}"), status


def create_app(config=None):
    cfg = load(config)
    clock.configure(cfg["APP_TZ"])
    _setup_logging()

    app = Flask(__name__)
    app.config.update(cfg)
    app.config["MAX_CONTENT_LENGTH"] = 256 * 1024
    app.jinja_env.trim_blocks = True
    app.jinja_env.lstrip_blocks = True
    app.jinja_env.globals.update(
        t=t, tn=tn, app_name=brand.NAME, csrf_token=auth.csrf_token, rupees=money.fmt,
        money_field=money.field, date_text=views.date_text, day_of=views.day_of,
        moment=views.moment, phone_display=forms.phone_display, days_ago=views.days_ago,
        days_left=views.days_left, year_needed=views.year_needed, step=views.step,
        take_flash=auth.take_flash, is_admin=auth.is_admin)

    from . import admin, client, clients, extras, helper, home, projects, public, settings
    from .helper import routes as helper_routes
    for module in (public, client, home, clients, projects, extras, settings, admin):
        app.register_blueprint(module.bp)
    app.register_blueprint(helper_routes.bp)
    from .cli import register
    register(app)

    @app.before_request
    def gate():
        g.started = time.monotonic()
        g.session = None
        g.acting = False
        endpoint = request.endpoint
        if endpoint == "helper.say":
            request.max_content_length = 9 * 1024 * 1024
        if endpoint == "static" or request.path.startswith("/c/"):
            return None  # client pages use the secret link, never the session
        g.session = auth.read_session()
        if endpoint in PUBLIC:
            if request.method == "POST":
                auth.check_csrf()
            return None
        if g.session is None:
            if request.path == "/" and request.method in ("GET", "HEAD"):
                return redirect(url_for("public.welcome"), 303)
            wanted = request.path
            if request.query_string:
                wanted += "?" + request.query_string.decode("latin-1")
            return redirect(url_for("public.login", next=wanted), 303)
        target_id = g.session["workspace_id"]
        acting_id = g.session.get("acting")
        if acting_id is not None and auth.is_admin():
            conn = db.open(acting_id)
            if conn is not None:
                target_id = acting_id
                g.session["workspace_id"] = acting_id
                g.acting = True
            else:
                auth.stop_acting()
                conn = db.open(target_id)
        else:
            conn = db.open(target_id)
        if conn is None:
            g.session = None
            g.acting = False
            if request.path == "/" and request.method in ("GET", "HEAD"):
                return redirect(url_for("public.welcome"), 303)
            wanted = request.path
            if request.query_string:
                wanted += "?" + request.query_string.decode("latin-1")
            return redirect(url_for("public.login", next=wanted), 303)
        auth.keep_session(g.session)
        g.store = store.WorkspaceStore(conn, target_id)
        g.workspace = g.store.workspace()
        if request.method == "POST":
            auth.check_csrf()
            if g.acting and not (endpoint or "").startswith("admin."):
                admin.before_change()
        if g.workspace["business_name"] is None and endpoint not in NO_SETUP \
                and not (endpoint or "").startswith("admin."):
            return redirect(url_for("settings.setup"), 303)
        return None

    @app.after_request
    def finish(response):
        endpoint = request.endpoint or ""
        if g.get("acting") and request.method == "POST" and not endpoint.startswith("admin."):
            admin.after_change(response)
        headers = response.headers
        if g.get("google_login"):
            headers["Content-Security-Policy"] = CSP_GOOGLE
            headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        elif endpoint == "helper.page":
            headers["Content-Security-Policy"] = CSP_HELPER
            headers["Referrer-Policy"] = "same-origin"
            headers["Permissions-Policy"] = "camera=(), microphone=(self), geolocation=()"
        else:
            headers["Content-Security-Policy"] = CSP
            headers["Referrer-Policy"] = "same-origin"
            headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        headers["X-Content-Type-Options"] = "nosniff"
        if cfg["HTTPS"]:
            headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.endpoint != "static":
            headers["Cache-Control"] = "private, no-store"
        if request.path.startswith("/c/"):
            headers["X-Robots-Tag"] = "noindex, nofollow"
        if g.get("new_anon"):
            auth.set_cookie(response, auth.ANON_COOKIE, g.new_anon)
        if g.get("new_nonce"):
            auth.set_cookie(response, auth.NONCE_COOKIE, g.new_nonce, max_age=auth.NONCE_LIFE)
        elif g.get("drop_nonce"):
            auth.drop_cookie(response, auth.NONCE_COOKIE)
        workspace = g.store.workspace_id if "store" in g else None
        request_log.info(json.dumps({
            "time": clock.now(), "ip": request.remote_addr, "workspace": workspace,
            "route": request.url_rule.rule if request.url_rule else None,
            "status": response.status_code,
            "ms": round((time.monotonic() - g.get("started", time.monotonic())) * 1000)}))
        return response

    @app.errorhandler(Refused)
    def refused(error):
        if error.status == 410:
            return _error_page(410)
        return _error_page(error.status, error.key)

    @app.errorhandler(HTTPException)
    def http_error(error):
        if error.code < 400:
            return error
        key = "error.csrf" if error.description == "csrf" else None
        g.setdefault("session", None)
        return _error_page(error.code, key)

    @app.errorhandler(Exception)
    def failed(error):
        _log_failure(error)
        g.session = None  # the page must not need the database
        if request.path.startswith("/c/") and request.method == "POST":
            return render_template("client_failed.html"), 500
        return render_template("error.html", status=500, message_key="error.http.500"), 500

    app.teardown_appcontext(db.close)
    app.wsgi_app = Prefix(app.wsgi_app, cfg["URL_PREFIX"]) if cfg["URL_PREFIX"] else app.wsgi_app
    if cfg["PROXY_HOPS"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=cfg["PROXY_HOPS"], x_proto=0, x_host=0,
                                x_port=0, x_prefix=0)
    return app
