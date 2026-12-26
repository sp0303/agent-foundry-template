"""Sessions, CSRF, throttle, sign-up, login, recovery and passwords."""
import hashlib
import hmac
import re
import secrets
import sqlite3

from flask import abort, current_app, g, request
from werkzeug.security import check_password_hash, generate_password_hash

from . import clock, db

SESSION_COOKIE = "ws_session"
ANON_COOKIE = "ws_anon"
IDLE = 30 * 86400
TOTAL = 90 * 86400
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
LOGIN_NAME = re.compile(r"[a-z0-9._-]{3,30}")


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def same(a, b):
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


# ---- sessions --------------------------------------------------------------

def read_session():
    """The signed-in session row, or None. Never writes."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    row = db.get().execute("SELECT * FROM sessions WHERE token_hash=?", (digest(token),)).fetchone()
    if row is None:
        return None
    now = clock.now()
    if now - row["last_seen_at"] >= IDLE or now - row["created_at"] >= TOTAL:
        return None
    return dict(row)


def keep_session(session):
    """The only writes a GET makes: last seen (hourly) and the week-4 stamp."""
    now = clock.now()
    conn = db.get()
    if now - session["last_seen_at"] >= 3600:
        conn.execute("UPDATE sessions SET last_seen_at=? WHERE token_hash=?",
                     (now, session["token_hash"]))
    row = conn.execute("SELECT created_at, week4_active_at FROM workspaces WHERE id=?",
                       (session["workspace_id"],)).fetchone()
    age = now - row["created_at"]
    if row["week4_active_at"] is None and 21 * 86400 <= age < 28 * 86400:
        conn.execute("UPDATE workspaces SET week4_active_at=? WHERE id=? AND week4_active_at IS NULL",
                     (now, session["workspace_id"]))


def start_session(response, workspace_id):
    """Inside no transaction. Also ends whatever session the browser had."""
    token = secrets.token_urlsafe(32)
    now = clock.now()
    old = request.cookies.get(SESSION_COOKIE)
    with db.tx() as conn:
        if old:
            conn.execute("DELETE FROM sessions WHERE token_hash=?", (digest(old),))
        conn.execute("INSERT INTO sessions(token_hash, workspace_id, csrf_token, created_at, last_seen_at) "
                     "VALUES (?,?,?,?,?)",
                     (digest(token), workspace_id, secrets.token_urlsafe(32), now, now))
    set_cookie(response, SESSION_COOKIE, token, max_age=TOTAL)


def set_cookie(response, name, value, max_age=None):
    cfg = current_app.config
    response.set_cookie(name, value, max_age=max_age, httponly=True, samesite="Lax",
                        secure=cfg["HTTPS"], path=cfg["URL_PREFIX"] or "/")


def drop_cookie(response):
    cfg = current_app.config
    response.delete_cookie(SESSION_COOKIE, path=cfg["URL_PREFIX"] or "/",
                           secure=cfg["HTTPS"], httponly=True, samesite="Lax")


def end_session(session):
    db.get().execute("DELETE FROM sessions WHERE token_hash=?", (session["token_hash"],))


def flash(message):
    """One pending message, shown on the next page. 'key' or 'key:number'."""
    db.get().execute("UPDATE sessions SET flash=? WHERE token_hash=?",
                     (message, g.session["token_hash"]))


def take_flash():
    session = g.get("session")
    if not session or not session["flash"] or request.method != "GET":
        return None
    db.get().execute("UPDATE sessions SET flash=NULL WHERE token_hash=?", (session["token_hash"],))
    key, _, argument = session["flash"].partition(":")
    session["flash"] = None
    return key, argument


# ---- CSRF ------------------------------------------------------------------

def csrf_token():
    if g.get("session"):
        return g.session["csrf_token"]
    token = request.cookies.get(ANON_COOKIE) or g.get("new_anon")
    if not token:
        token = g.new_anon = secrets.token_urlsafe(32)
    return token


def check_csrf():
    sent = request.form.get("csrf", "")
    wanted = g.session["csrf_token"] if g.session else request.cookies.get(ANON_COOKIE, "")
    if not wanted or not sent or not same(sent, wanted):
        abort(400, "csrf")


# ---- throttle --------------------------------------------------------------

def _hashed(*parts):
    return digest("\x00".join(parts))


def client_ip():
    return request.remote_addr or "?"


def throttle(rules):
    """Count this try against each (key, limit, window). 429 when one is full.

    Returns the row ids, so a success can be forgotten.
    """
    now = clock.now()
    with db.tx() as conn:
        for key, limit, window in rules:
            count = conn.execute("SELECT COUNT(*) FROM attempts WHERE key=? AND at>?",
                                 (key, now - window)).fetchone()[0]
            if count >= limit:
                abort(429)
        return [conn.execute("INSERT INTO attempts(key, at) VALUES (?,?)", (key, now)).lastrowid
                for key, _limit, _window in rules]


def forget(ids):
    with db.tx() as conn:
        conn.executemany("DELETE FROM attempts WHERE rowid=?", [(i,) for i in ids])


def secret_attempt(name):
    ip = client_ip()
    return throttle([(_hashed("name-ip", name, ip), 8, 900), (_hashed("ip", ip), 60, 900),
                     (_hashed("name", name), 50, 3600)])


def signup_attempt():
    throttle([(_hashed("signup", client_ip()), 10, 3600)])


def question_attempt(item_id):
    throttle([(_hashed("q-item", str(item_id)), 10, 3600), (_hashed("q-ip", client_ip()), 60, 3600)])


# ---- passwords, codes, accounts -------------------------------------------

def hash_password(password):
    return generate_password_hash(password, method=current_app.config["PASSWORD_HASH_METHOD"])


def _dummy_hash():
    cache = current_app.extensions
    if "dummy_hash" not in cache:
        cache["dummy_hash"] = hash_password(secrets.token_urlsafe(16))
    return cache["dummy_hash"]


def password_problem(password, login_name):
    if not 8 <= len(password) <= 128:
        return "error.password.length"
    if password.lower() == login_name:
        return "error.password.same"
    return None


def new_recovery_code():
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(20))
    return "-".join(raw[i:i + 4] for i in range(0, 20, 4))


def recovery_digest(code):
    return digest(re.sub(r"[\s-]", "", code).upper())


def channel_for(code):
    """The label for a sign-up code, or None when no such code."""
    found = None
    wanted = code.strip().upper()
    for known, channel in current_app.config["SIGNUP_CODES"].items():
        if same(wanted, known):
            found = channel
    return found


def create_workspace(login_name, password, channel):
    """(workspace id, recovery code), or None when the login name is taken."""
    code = new_recovery_code()
    hashed = hash_password(password)
    try:
        with db.tx() as conn:
            row = conn.execute(
                "INSERT INTO workspaces(login_name, password_hash, recovery_hash, channel, created_at) "
                "VALUES (?,?,?,?,?)",
                (login_name, hashed, recovery_digest(code), channel, clock.now()))
    except sqlite3.IntegrityError:
        return None
    return row.lastrowid, code


def check_login(login_name, password):
    """The workspace id, or None. Unknown names cost the same as wrong passwords."""
    row = db.get().execute("SELECT id, password_hash FROM workspaces WHERE login_name=?",
                           (login_name,)).fetchone()
    ok = check_password_hash(row["password_hash"] if row else _dummy_hash(), password)
    return row["id"] if row and ok else None


def password_matches(workspace_id, password):
    row = db.get().execute("SELECT password_hash FROM workspaces WHERE id=?",
                           (workspace_id,)).fetchone()
    return check_password_hash(row["password_hash"], password)


def recover(login_name, code, password):
    """(workspace id, new code) after ending all sessions, or None."""
    fresh = new_recovery_code()
    hashed = hash_password(password)
    with db.tx() as conn:
        row = conn.execute("SELECT id, recovery_hash FROM workspaces WHERE login_name=?",
                           (login_name,)).fetchone()
        ok = same(recovery_digest(code), row["recovery_hash"] if row else digest(""))
        if not row or not ok:
            return None
        conn.execute("UPDATE workspaces SET password_hash=?, recovery_hash=? WHERE id=?",
                     (hashed, recovery_digest(fresh), row["id"]))
        conn.execute("DELETE FROM sessions WHERE workspace_id=?", (row["id"],))
    return row["id"], fresh


def change_password(session, password):
    hashed = hash_password(password)
    with db.tx() as conn:
        conn.execute("UPDATE workspaces SET password_hash=? WHERE id=?",
                     (hashed, session["workspace_id"]))
        conn.execute("DELETE FROM sessions WHERE workspace_id=? AND token_hash<>?",
                     (session["workspace_id"], session["token_hash"]))


def replace_recovery_code(workspace_id):
    code = new_recovery_code()
    with db.tx() as conn:
        conn.execute("UPDATE workspaces SET recovery_hash=? WHERE id=?",
                     (recovery_digest(code), workspace_id))
    return code
