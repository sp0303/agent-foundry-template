"""Sessions, CSRF, throttling and the account pages (architecture.md 5.9, 8).

This module works before a family is known, so it uses the raw connection."""
import hashlib
import hmac
import ipaddress
import logging
import re
import secrets
import sqlite3
from urllib.parse import urlsplit

from flask import Blueprint, abort, current_app, g, redirect, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from . import clock, db
from .forms import Form, clean
from .text import t
from .web import go, owner_required, page, saved

bp = Blueprint("auth", __name__)

CONSENT_VERSION = "2026-12"
SESSION_COOKIE = "smriticare_session"
ANON_COOKIE = "smriticare_anon"
IDLE = 30 * 86400
LIFETIME = 90 * 86400
INVITE_LIFE = 7 * 86400
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
# throttle kind: (limit, window in seconds)
LIMITS = {"pair": (8, 900), "ip": (60, 900), "name": (50, 3600), "signup": (10, 3600)}
log = logging.getLogger("smriticare")


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    return generate_password_hash(password, method=current_app.config["PASSWORD_METHOD"])


# --- cookies, sessions, CSRF ------------------------------------------------

def cookie_settings() -> dict:
    parts = urlsplit(current_app.config["PUBLIC_URL"])
    return {"path": parts.path or "/", "secure": parts.scheme == "https", "httponly": True,
            "samesite": "Lax"}


def load_session() -> None:
    """Join the session to its user on every request, so removal takes effect at once."""
    g.user = None
    g.session = None
    g.dead_session = False
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return
    row = g.db.execute(
        "SELECT s.token_hash, s.csrf_token, s.flash, s.created_at AS session_created, s.last_seen_at, "
        "u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=?", (digest(token),)).fetchone()
    now = clock.now()
    if row is None or now - row["last_seen_at"] >= IDLE or now - row["session_created"] >= LIFETIME:
        g.dead_session = True
        return
    g.user = row
    g.session = row
    if now - row["last_seen_at"] >= 3600:
        with db.tx(g.db):
            g.db.execute("UPDATE sessions SET last_seen_at=? WHERE token_hash=?", (now, row["token_hash"]))


def start_session(user_id: int, flash: str | None = None) -> None:
    """Inside a transaction. The cookie is set after the response is built."""
    token = secrets.token_urlsafe(32)
    now = clock.now()
    g.db.execute("INSERT INTO sessions (token_hash, user_id, csrf_token, flash, created_at, last_seen_at) "
                 "VALUES (?,?,?,?,?,?)", (digest(token), user_id, secrets.token_urlsafe(32), flash, now, now))
    g.new_session_token = token


def set_flash(key: str) -> None:
    with db.tx(g.db):
        g.db.execute("UPDATE sessions SET flash=? WHERE token_hash=?", (key, g.session["token_hash"]))


def pop_flash() -> str | None:
    """The pending message, shown once. Called while a page is rendered."""
    if not g.get("session") or "flash_message" in g:
        return g.get("flash_message")
    key = g.session["flash"]
    g.flash_message = None
    if key:
        with db.tx(g.db):
            g.db.execute("UPDATE sessions SET flash=NULL WHERE token_hash=?", (g.session["token_hash"],))
        key, _, number = key.partition("|")  # "flash.key|3" carries a count
        g.flash_message = t(key, n=number)
    return g.flash_message


def csrf_token() -> str:
    if g.get("session"):
        return g.session["csrf_token"]
    token = g.get("anon_token") or request.cookies.get(ANON_COOKIE)
    if not token or not re.fullmatch(r"[A-Za-z0-9_-]{20,64}", token):
        token = secrets.token_urlsafe(32)
    g.anon_token = token
    return token


def csrf_ok() -> bool:
    expected = g.session["csrf_token"] if g.session else request.cookies.get(ANON_COOKIE)
    sent = request.form.get("csrf", "")
    return bool(expected and sent) and hmac.compare_digest(expected.encode(), sent.encode())


def safe_next(target: str | None) -> str | None:
    """A path on this site only."""
    if (not target or not target.startswith("/") or target.startswith("//")
            or "\\" in target or any(ord(c) < 32 or ord(c) == 127 for c in target)):
        return None
    return target


# --- throttling -------------------------------------------------------------

def client_ip() -> str:
    """The address to throttle: an IPv6 caller usually holds a whole /64."""
    raw = request.remote_addr or ""
    try:
        address = ipaddress.ip_address(raw.split("%")[0])
    except ValueError:
        return raw
    if address.version == 6:
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network((address, 64), strict=False))
    return str(address)


def _attempt(kind: str, value: str, scope: str) -> tuple[int, int]:
    """Record an attempt and return (row id, how many are now inside the window)."""
    key = digest(f"{scope}{kind}:{value}")
    now = clock.now()
    row_id = g.db.execute("INSERT INTO attempts (key, at) VALUES (?,?)", (key, now)).lastrowid
    count = g.db.execute("SELECT COUNT(*) FROM attempts WHERE key=? AND at>?",
                         (key, now - LIMITS[kind][1])).fetchone()[0]
    return row_id, count


def throttle(*checks: tuple, scope: str = "") -> list[int]:
    """Count a try before checking it; 429 once any limit is passed."""
    with db.tx(g.db):
        results = [(kind, *_attempt(kind, value, scope)) for kind, value in checks]
    if any(count > LIMITS[kind][0] for kind, _, count in results):
        abort(429)
    return [row_id for _, row_id, _ in results]


def throttle_password(name: str, scope: str = "") -> list[int]:
    """The name is counted only for tries the address limits let through, so one address
    cannot lock somebody out. Logging in, recovery and confirmation are counted apart."""
    ip = client_ip()
    tries = throttle(("pair", f"{name}|{ip}"), ("ip", ip), scope=scope)
    return tries + throttle(("name", name), scope=scope)


def forgive(row_ids: list[int]) -> None:
    """A successful try is not counted against anyone."""
    with db.tx(g.db):
        g.db.executemany("DELETE FROM attempts WHERE rowid=?", [(row_id,) for row_id in row_ids])


def still_holds(user_id: int, password_hash: str) -> bool:
    """Inside a transaction: is the password that was just checked still the stored one?
    Another request may have changed or reset it while we were hashing."""
    return g.db.execute("SELECT 1 FROM users WHERE id=? AND password_hash=?",
                        (user_id, password_hash)).fetchone() is not None


def confirm_password(password: str) -> bool:
    """Re-check the logged-in user's password, throttled like a login."""
    tries = throttle_password(g.user["login_name"], "confirm-")
    if not check_password_hash(g.user["password_hash"], password):
        return False
    forgive(tries)
    return True


# --- shared field rules -----------------------------------------------------

def read_login_name(form: Form) -> str:
    name = (clean(form.data.get("login_name")) or "").lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,30}", name):
        form.fail("login_name", "auth.error.login_name")
    return name


def read_password(form: Form, field: str, login_name: str) -> str:
    password = form.data.get(field, "")
    if not 10 <= len(password) <= 128:
        form.fail(field, "auth.error.password_length")
    elif password.lower() == login_name:
        form.fail(field, "auth.error.password_is_name")
    return password


def read_new_member(form: Form) -> dict:
    display_name = form.text("display_name", required=True)
    login_name = read_login_name(form)
    password = read_password(form, "password", login_name)
    form.ticked("consent")
    return {"display_name": display_name, "login_name": login_name, "password": password}


def new_recovery_code() -> str:
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(20))
    return "-".join(code[i:i + 4] for i in range(0, 20, 4))


def recovery_digest(code: str) -> str:
    return digest(re.sub(r"[\s-]", "", code).upper())


def insert_user(family_id: int, member: dict, password_hash: str, role: str,
                recovery_hash: str | None = None) -> int:
    now = clock.now()
    return g.db.execute(
        "INSERT INTO users (family_id, login_name, display_name, password_hash, role, recovery_hash, "
        "consent_version, consented_at, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (family_id, member["login_name"], member["display_name"], password_hash, role, recovery_hash,
         CONSENT_VERSION, now, now)).lastrowid


# --- sign-up, login, logout, recovery ---------------------------------------

def sign_up_channel(code: str) -> str | None:
    """The channel label of a sign-up code, or None if it is not one we know."""
    found = None
    sent = code.strip().upper().encode("utf-8")
    for known, channel in current_app.config["SIGNUP_CODES"].items():
        if hmac.compare_digest(known.encode("utf-8"), sent):
            found = channel
    return found


@bp.route("/signup", methods=["GET", "POST"])
def signup():
    if g.user:
        return go("home.home")
    values, errors = {"code": request.args.get("code", "")[:40]}, {}
    if request.method == "POST":
        throttle(("signup", client_ip()))
        values = request.form
        form = Form(request.form)
        member = read_new_member(form)
        family_name = form.text("family_name", required=True)
        channel = sign_up_channel(request.form.get("code", ""))
        if channel is None and not current_app.config["OPEN_SIGNUP"]:
            form.fail("code", "auth.error.code")
        if not form.errors:
            password_hash = hash_password(member["password"])
            code = new_recovery_code()
            try:
                with db.tx(g.db):
                    family_id = g.db.execute(
                        "INSERT INTO families (name, channel, created_at) VALUES (?,?,?)",
                        (family_name, channel or "none", clock.now())).lastrowid
                    user_id = insert_user(family_id, member, password_hash, "owner", recovery_digest(code))
                    start_session(user_id)
                return page("recovery_code.html", code=code, next_url=url_for("start.start"))
            except sqlite3.IntegrityError:
                form.fail("login_name", "auth.error.name_taken")
        errors = form.errors
    return page("signup.html", 400 if errors else 200, values=values, errors=errors,
                need_code=not current_app.config["OPEN_SIGNUP"])


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return go("home.home")
    values, errors = {}, {}
    if request.method == "POST":
        values = request.form
        name = (clean(request.form.get("login_name")) or "").lower()[:30]
        password = request.form.get("password", "")[:128]
        tries = throttle_password(name)
        user = g.db.execute("SELECT * FROM users WHERE login_name=?", (name,)).fetchone()
        stored = user["password_hash"] if user else current_app.config["DUMMY_HASH"]
        ok = check_password_hash(stored, password) and user is not None
        if ok:
            with db.tx(g.db):
                ok = still_holds(user["id"], stored)
                if ok:
                    start_session(user["id"])
        if ok:
            forgive(tries)
            target = safe_next(request.form.get("next"))
            return redirect(request.script_root + target, 303) if target else go("home.home")
        errors = {"login_name": t("auth.error.login")}
    if g.dead_session:
        g.clear_session_cookie = True
    return page("login.html", 400 if errors else 200, values=values, errors=errors,
                next=safe_next(request.values.get("next")), logged_out=g.dead_session)


@bp.post("/logout")
def logout():
    with db.tx(g.db):
        g.db.execute("DELETE FROM sessions WHERE token_hash=?", (g.session["token_hash"],))
    g.clear_session_cookie = True
    return go("public.welcome")


@bp.route("/recover", methods=["GET", "POST"])
def recover():
    values, errors = {}, {}
    if request.method == "POST":
        values = request.form
        name = (clean(request.form.get("login_name")) or "").lower()[:30]
        tries = throttle_password(name, "recover-")
        sent = recovery_digest(request.form.get("code", "")[:64])
        user = g.db.execute("SELECT * FROM users WHERE login_name=? AND role='owner'", (name,)).fetchone()
        matches = hmac.compare_digest(user["recovery_hash"] if user else digest(""), sent)
        if user and matches:
            form = Form(request.form)
            password = read_password(form, "password", name)
            if form.errors:
                forgive(tries)
                errors = form.errors
            else:
                password_hash, code = hash_password(password), new_recovery_code()
                with db.tx(g.db):
                    changed = g.db.execute(
                        "UPDATE users SET password_hash=?, recovery_hash=?, must_change_password=0 "
                        "WHERE id=? AND recovery_hash=?",
                        (password_hash, recovery_digest(code), user["id"], sent)).rowcount
                    if changed:
                        g.db.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
                        start_session(user["id"])
                if changed:
                    forgive(tries)
                    return page("recovery_code.html", code=code, next_url=url_for("home.home"))
                errors = {"login_name": t("auth.error.recover")}
        else:
            errors = {"login_name": t("auth.error.recover")}
    return page("recover.html", 400 if errors else 200, values=values, errors=errors)


# --- joining with an invite -------------------------------------------------

def _invite(token: str):
    return g.db.execute(
        "SELECT i.family_id, f.name AS family_name, u.display_name AS owner_name FROM invites i "
        "JOIN families f ON f.id=i.family_id JOIN users u ON u.family_id=i.family_id AND u.role='owner' "
        "WHERE i.token_hash=? AND i.used_at IS NULL AND i.expires_at>?",
        (digest(token), clock.now())).fetchone()


class _Gone(Exception):
    pass


@bp.route("/join/<token>", methods=["GET", "POST"])
def join(token):
    if g.user:
        return page("join_logged_in.html")
    invite = _invite(token)
    if invite is None:
        return page("join_unusable.html", 410)
    values, errors = {}, {}
    if request.method == "POST":
        values = request.form
        form = Form(request.form)
        member = read_new_member(form)
        if not form.errors:
            password_hash = hash_password(member["password"])
            try:
                with db.tx(g.db):
                    now = clock.now()
                    used = g.db.execute(
                        "UPDATE invites SET used_at=? WHERE token_hash=? AND used_at IS NULL AND expires_at>?",
                        (now, digest(token), now)).rowcount
                    if used != 1:
                        raise _Gone()
                    user_id = insert_user(invite["family_id"], member, password_hash, "member")
                    g.db.execute(
                        "UPDATE families SET second_member_at=? WHERE id=? AND second_member_at IS NULL "
                        "AND (SELECT COUNT(*) FROM users WHERE family_id=families.id)=2",
                        (now, invite["family_id"]))
                    start_session(user_id, flash="flash.joined")
                return go("home.home")
            except _Gone:
                return page("join_unusable.html", 410)
            except sqlite3.IntegrityError:
                form.fail("login_name", "auth.error.name_taken")
        errors = form.errors
    return page("join.html", 400 if errors else 200, invite=invite, values=values, errors=errors)


# --- my account -------------------------------------------------------------

@bp.route("/account", methods=["GET", "POST"])
def account():
    values, errors = {"display_name": g.user["display_name"]}, {}
    if request.method == "POST":
        values = request.form
        form = Form(request.form)
        display_name = form.text("display_name", required=True)
        if not form.errors:
            with db.tx(g.db):
                g.db.execute("UPDATE users SET display_name=? WHERE id=?", (display_name, g.user["id"]))
            return saved("flash.saved", "auth.account")
        errors = form.errors
    return page("account.html", 400 if errors else 200, values=values, errors=errors)


@bp.route("/account/password", methods=["GET", "POST"])
def password():
    errors = {}
    if request.method == "POST":
        form = Form(request.form)
        new_password = read_password(form, "password", g.user["login_name"])
        if not confirm_password(request.form.get("current", "")[:128]):
            form.fail("current", "auth.error.current_password")
        if not form.errors:
            password_hash = hash_password(new_password)
            with db.tx(g.db):
                if not still_holds(g.user["id"], g.user["password_hash"]):
                    return go("auth.login")
                g.db.execute("UPDATE users SET password_hash=?, must_change_password=0 WHERE id=?",
                             (password_hash, g.user["id"]))
                g.db.execute("DELETE FROM sessions WHERE user_id=? AND token_hash<>?",
                             (g.user["id"], g.session["token_hash"]))
            return saved("flash.password_changed", "home.home")
        errors = form.errors
    return page("password.html", 400 if errors else 200, errors=errors,
                forced=bool(g.user["must_change_password"]))


@bp.post("/account/recovery-code")
@owner_required
def recovery_code():
    if not confirm_password(request.form.get("password", "")[:128]):
        return page("account.html", 400, values={"display_name": g.user["display_name"]},
                    errors={"code_password": t("auth.error.current_password")})
    code = new_recovery_code()
    with db.tx(g.db):
        if not still_holds(g.user["id"], g.user["password_hash"]):
            return go("auth.login")
        g.db.execute("UPDATE users SET recovery_hash=? WHERE id=?", (recovery_digest(code), g.user["id"]))
    return page("recovery_code.html", code=code, next_url=url_for("auth.account"))


def temporary_password() -> tuple[str, str]:
    """A temporary password and its hash, made before any write lock is taken."""
    temporary = "".join(secrets.choice(CODE_ALPHABET) for _ in range(12))
    return temporary, hash_password(temporary)


def apply_temporary(conn, user_id: int, password_hash: str) -> None:
    """Inside a transaction: it must be changed at next login, and all sessions end."""
    conn.execute("UPDATE users SET password_hash=?, must_change_password=1 WHERE id=?",
                 (password_hash, user_id))
    conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))


def set_temporary_password(user_id: int) -> str:
    """For the owner resetting a member; the caller has checked the family."""
    temporary, password_hash = temporary_password()
    with db.tx(g.db):
        apply_temporary(g.db, user_id, password_hash)
    return temporary
