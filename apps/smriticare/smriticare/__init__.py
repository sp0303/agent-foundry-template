"""SmritiCare: a family's doctor-visit file."""
import json
import logging
import os
import sys
import time
import traceback
from tempfile import SpooledTemporaryFile
from urllib.parse import urlsplit

import click
from flask import Flask, Request, current_app, g, redirect, render_template, request, url_for
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.routing import IntegerConverter, RequestRedirect, ValidationError

from . import auth, clock, config as settings, db, fmt
from .forms import Stale, new_form_key, row_id
from .store import FamilyStore, RecordsFull
from .text import APP_NAME, t

__version__ = "1.0.0"
PUBLIC = {"static", "healthz", "public.welcome", "public.sample", "public.privacy", "public.goodbye",
          "auth.signup", "auth.login", "auth.signup_finish", "auth.join", "auth.join_finish"}
MAX_REQUEST = 25 * 1024 * 1024
MAX_FORM = 1024 * 1024  # every route that takes no file
MAX_HELPER_BODY = 9 * 1024 * 1024
UPLOAD_ROUTES = {"reports.new", "wrapup.part_photo", "helper.say"}
PAGE_CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; "
            "connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
GOOGLE_CSP = ("default-src 'none'; script-src 'self' https://accounts.google.com/gsi/client; "
              "style-src 'self' https://accounts.google.com/gsi/style; img-src 'self'; font-src 'self'; "
              "connect-src 'self' https://accounts.google.com/gsi/; "
              "frame-src https://accounts.google.com/gsi/; "
              "form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
HELPER_CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; "
              "connect-src 'self' wss://generativelanguage.googleapis.com; media-src blob:; "
              "form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
log = logging.getLogger("smriticare")


class Prefix:
    """Serve under a path such as /smriticare whether or not the proxy strips it."""

    def __init__(self, app, prefix: str):
        self.app, self.prefix = app, prefix

    def __call__(self, environ, start_response):
        environ["SCRIPT_NAME"] = self.prefix
        path = environ.get("PATH_INFO", "")
        if path == self.prefix or path.startswith(self.prefix + "/"):
            environ["PATH_INFO"] = path[len(self.prefix):] or "/"
        return self.app(environ, start_response)


class UploadRequest(Request):
    """Keep large uploads on the data disk while they are being read."""

    def _get_file_stream(self, total_content_length, content_type, filename=None, content_length=None):
        return SpooledTemporaryFile(max_size=500 * 1024, mode="rb+",
                                    dir=os.path.join(current_app.config["DATA_DIR"], "tmp"))


class RecordId(IntegerConverter):
    """Every <int:...> in a route is a record number: the same parser as for a form's."""

    def to_python(self, value: str) -> int:
        number = row_id(value)
        if not number:
            raise ValidationError()
        return number


def create_app(config: dict | None = None) -> Flask:
    os.umask(0o077)
    values = settings.load(config)
    app = Flask(__name__)
    app.url_map.converters["int"] = RecordId
    app.request_class = UploadRequest
    app.config.update(values)
    app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST
    clock.configure(values["APP_TZ"])
    _set_up_logging()

    # The command line (init, backup, ...) must work before the database is up to date.
    if click.get_current_context(silent=True) is None:
        if db.version(db.mongo(values)) != db.latest_version():
            raise SystemExit("smriticare: the database is not ready; run: flask --app smriticare init")
        db.make_dirs(values["DATA_DIR"])

    _register(app)

    prefix = urlsplit(values["PUBLIC_URL"]).path.rstrip("/")
    if prefix:
        app.wsgi_app = Prefix(app.wsgi_app, prefix)
    if values["PROXY_HOPS"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=values["PROXY_HOPS"], x_proto=0, x_host=0)
    return app


def _set_up_logging() -> None:
    if not any(getattr(h, "smriticare", False) for h in log.handlers):
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(message)s"))
        handler.smriticare = True
        log.addHandler(handler)
    log.setLevel(logging.INFO)


def _register(app: Flask) -> None:
    from . import (admin, brief, cli, doctors, family, follow_ups, home, medicines, people, public,
                   questions, reports, slip, start, visits, wrapup)
    from .helper import routes as helper_routes

    for module in (public, auth, home, start, people, medicines, reports, questions, doctors, visits,
                   wrapup, follow_ups, family, slip, admin):
        app.register_blueprint(module.bp)
    app.register_blueprint(helper_routes.bp)
    app.add_url_rule("/healthz", "healthz", public.healthz)
    cli.register(app)

    app.jinja_env.globals.update(t=t, typed_words=fmt.typed_words, app_name=APP_NAME, csrf_token=auth.csrf_token,
                                 form_key=new_form_key, pop_flash=auth.pop_flash,
                                 is_admin=auth.is_admin,
                                 who_line=brief.who_line, since_line=brief.since_line,
                                 dose_cells=medicines.dose_cells, slip_words=slip.link_for,
                                 slip_offer=slip.offer_for, ai_state=slip.family_state)
    app.jinja_env.filters.update(day=fmt.day, time_of_day=fmt.time_of_day, moment=fmt.moment,
                                 milli=fmt.milli, dose=fmt.dose, dose_display=fmt.dose_display,
                                 fraction=fmt.fraction, file_size=fmt.file_size,
                                 keep_doses=fmt.keep_doses)
    app.jinja_env.trim_blocks = True
    app.jinja_env.lstrip_blocks = True

    app.before_request(_before_request)
    app.after_request(_after_request)
    app.teardown_request(_teardown)
    app.register_error_handler(HTTPException, _http_error)
    app.register_error_handler(Stale, lambda error: _error_page(409))
    app.register_error_handler(people.PlanFull,
                               lambda full: (render_template("people_full.html", limit=full.limit), 409))
    app.register_error_handler(RecordsFull, lambda full: _error_page(409, "error.records_full"))
    app.register_error_handler(Exception, _server_error)


# --- every request ----------------------------------------------------------

def _is_acting_change() -> bool:
    return (request.method == "POST" and bool(g.get("acting"))
            and not (request.endpoint or "").startswith("admin."))


def _before_request():
    g.started = time.perf_counter()
    if request.endpoint in ("static", "healthz"):
        return None
    auth.load_session()
    if request.endpoint == "helper.say":
        request.max_content_length = MAX_HELPER_BODY
        if (request.content_length or 0) > MAX_HELPER_BODY:
            return _error_page(413)
    elif request.endpoint not in UPLOAD_ROUTES:
        # Refused from the declared length, before any of the body is read.
        request.max_content_length = MAX_FORM
        if (request.content_length or 0) > MAX_FORM:
            return _error_page(413)

    if g.user is None and request.endpoint not in PUBLIC:
        # Default deny: unknown paths look the same as private ones.
        if request.path == "/":
            return redirect(url_for("public.welcome"), 303)
        wanted = request.full_path.rstrip("?") if _can_get() else None
        return redirect(url_for("auth.login", next=wanted), 303)
    if g.user is not None:
        g.store = FamilyStore(g.user["family_id"], current_app.config["MAX_RECORDS"])
    if request.method == "POST" and request.endpoint is not None and not auth.csrf_ok():
        return _error_page(400, "error.csrf")
    if _is_acting_change():
        from . import admin
        admin.before_change()
        g._acting_logged = True
    return None


def _can_get() -> bool:
    try:
        current_app.url_map.bind_to_environ(request.environ).match(method="GET")
    except RequestRedirect:
        return True
    except HTTPException as error:
        return error.code != 405
    return True


def _after_request(response):
    if g.get("_acting_logged"):
        from . import admin
        admin.after_change(response)
    app_config = current_app.config
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "private, no-store"
    google_page = bool(g.get("google_page"))
    helper_page = request.endpoint == "helper.page"
    if response.mimetype == "text/html":
        if google_page:
            response.headers["Content-Security-Policy"] = GOOGLE_CSP
        elif helper_page:
            response.headers["Content-Security-Policy"] = HELPER_CSP
        else:
            response.headers["Content-Security-Policy"] = PAGE_CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin" if google_page else "same-origin"
    response.headers["Permissions-Policy"] = (
        "camera=(), microphone=(self), geolocation=()" if helper_page
        else "camera=(), microphone=(), geolocation=()"
    )
    if app_config["PUBLIC_URL"].startswith("https:"):
        response.headers["Strict-Transport-Security"] = "max-age=31536000"

    if request.endpoint not in ("static", "healthz"):
        cookie = auth.cookie_settings()
        if g.get("new_session_token"):
            response.set_cookie(auth.SESSION_COOKIE, g.new_session_token, max_age=auth.LIFETIME, **cookie)
        elif g.get("clear_session_cookie"):
            response.delete_cookie(auth.SESSION_COOKIE, **cookie)
        if g.get("anon_token") and g.anon_token != request.cookies.get(auth.ANON_COOKIE):
            response.set_cookie(auth.ANON_COOKIE, g.anon_token, **cookie)
        if g.get("new_nonce_hash"):
            response.set_cookie(auth.NONCE_COOKIE, g.new_nonce_hash, max_age=auth.NONCE_LIFE, **cookie)
        elif g.get("clear_nonce_cookie"):
            response.delete_cookie(auth.NONCE_COOKIE, **cookie)
        if g.get("new_pending_token"):
            response.set_cookie(auth.PENDING_COOKIE, g.new_pending_token, max_age=auth.PENDING_LIFE, **cookie)
        elif g.get("clear_pending_cookie"):
            response.delete_cookie(auth.PENDING_COOKIE, **cookie)
        _log_request(response.status_code)
    return response


def _log_request(status: int) -> None:
    """One line, with the route pattern and never the real path, query or values."""
    user = g.get("user")
    log.info(json.dumps({
        "at": clock.now(), "ip": request.remote_addr,
        "user": user["id"] if user else None, "family": user["family_id"] if user else None,
        "method": request.method, "route": request.url_rule.rule if request.url_rule else None,
        "status": status, "ms": round((time.perf_counter() - g.get("started", time.perf_counter())) * 1000),
    }))


def _teardown(_error):
    db.close()


# --- errors -----------------------------------------------------------------

def _error_page(status: int, message: str | None = None):
    known = (400, 403, 404, 405, 409, 413, 429, 500, 507)
    key = message or f"error.{status if status in known else 400}"
    return render_template("error.html", message=t(key), status=status), status


def _http_error(error: HTTPException):
    if error.code is None or error.code < 400:
        return error
    if error.code == 404 and request.method == "POST" and request.form.get("page") and g.get("user"):
        return render_template("gone.html", posted=request.form), 409
    return _error_page(error.code)


def _server_error(error: Exception):
    # Not the message: it can quote what someone typed.
    stack = [f"{os.path.basename(f.filename)}:{f.lineno} {f.name}"
             for f in traceback.extract_tb(error.__traceback__)]
    log.error(json.dumps({"error": type(error).__name__, "stack": stack,
                          "route": request.url_rule.rule if request.url_rule else None}))
    return _error_page(500)
