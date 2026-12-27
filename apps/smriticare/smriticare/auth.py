"""Sessions, CSRF, Google login, throttling, operator acting and account pages.

Sessions, throttling, nonces, pending logins and blocked emails live in MongoDB;
family and user rows live in the family DB."""
import hashlib
import hmac
import ipaddress
import re
import secrets
import sqlite3
from urllib.parse import urlsplit

from flask import Blueprint, abort, current_app, g, redirect, request, url_for
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from . import clock, db, google
from .forms import Form
from .text import t
from .web import go, page, saved

bp = Blueprint("auth", __name__)

CONSENT_VERSION = "2026-12"
SESSION_COOKIE = "smriticare_session"
ANON_COOKIE = "smriticare_anon"
NONCE_COOKIE = "smriticare_nonce"
PENDING_COOKIE = "smriticare_pending"
IDLE = 30 * 86400
LIFETIME = 90 * 86400
NONCE_LIFE = 600
PENDING_LIFE = 900
INVITE_LIFE = 7 * 86400
# throttle kind: (limit, window in seconds)
LIMITS = {"ip": (60, 900), "code_ip": (10, 900), "code_pending": (5, 900)}


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


# --- cookies, sessions, CSRF ------------------------------------------------

def cookie_settings() -> dict:
    parts = urlsplit(current_app.config["PUBLIC_URL"])
    return {"path": parts.path or "/", "secure": parts.scheme == "https", "httponly": True,
            "samesite": "Lax"}


def is_blocked(email: str | None, sub: str | None = None) -> bool:
    clean_email = (email or "").strip().lower()
    clean_sub = (sub or "").strip()
    clauses = []
    if clean_email:
        clauses.append({"_id": clean_email})
    if clean_sub:
        clauses.append({"subs": clean_sub})
    if not clauses:
        return False
    query = clauses[0] if len(clauses) == 1 else {"$or": clauses}
    return db.mongo()["blocked"].find_one(query, {"_id": 1}) is not None


def set_blocked(email: str, blocked: bool, sub: str | None = None) -> None:
    """Block or unblock an email address (and its Google sub). Blocking ends all of that person's sessions."""
    clean_email = (email or "").strip().lower()
    clean_sub = (sub or "").strip()
    if not clean_email:
        return
    mdb = db.mongo()
    if not blocked:
        mdb["blocked"].delete_one({"_id": clean_email})
        return
    subs = {clean_sub} if clean_sub else set()
    to_end = []
    for doc in mdb["families"].find({"tables.users.email": clean_email}, {"_id": 1, "tables.users": 1}):
        for user in (doc.get("tables") or {}).get("users") or []:
            if (user.get("email") or "").strip().lower() == clean_email:
                if user.get("google_sub"):
                    subs.add(user["google_sub"])
                to_end.append((user["id"], doc["_id"]))
    record = {"_id": clean_email, "at": clock.now()}
    if subs:
        record["subs"] = sorted(subs)
    mdb["blocked"].replace_one({"_id": clean_email}, record, upsert=True)
    for user_id, family_id in to_end:
        mdb["sessions"].delete_many({"user_id": user_id, "family_id": family_id})


def is_admin() -> bool:
    """True when the real signed-in person's verified Google email is in ADMIN_EMAILS."""
    real = g.get("real_user")
    if not real:
        return False
    email = (real.get("email") or "").strip().lower()
    return bool(email and email in current_app.config["ADMIN_EMAILS"])


def who() -> dict | None:
    """Identity summary for the signed-in person, or None."""
    real = g.get("real_user")
    user = g.get("user")
    if not real or not user:
        return None
    return {
        "email": (real.get("email") or "").strip().lower(),
        "owner_id": user["family_id"],
        "person_id": real["id"],
        "admin": is_admin(),
        "acting": bool(g.get("acting")),
    }


def load_session() -> None:
    """Join the session in MongoDB to its user on every request, so removal takes effect at once."""
    g.user = None
    g.real_user = None
    g.session = None
    g.acting = False
    g.acting_family = None
    g.dead_session = False
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return
    sessions = db.mongo()["sessions"]
    session_doc = sessions.find_one({"_id": digest(token)})
    now = clock.now()
    if (session_doc is None or now - session_doc["last_seen_at"] >= IDLE
            or now - session_doc["created_at"] >= LIFETIME):
        g.dead_session = True
        return
    conn = db.open(session_doc["family_id"])
    if conn is None:
        g.dead_session = True
        return
    user = conn.execute(
        "SELECT * FROM users WHERE id=? AND family_id=?",
        (session_doc["user_id"], session_doc["family_id"]),
    ).fetchone()
    if user is None:
        db.close()
        g.dead_session = True
        return
    real = dict(user)
    if is_blocked(real.get("email"), real.get("google_sub")):
        db.close()
        g.dead_session = True
        return
    session_meta = {
        "token_hash": session_doc["_id"],
        "user_id": session_doc["user_id"],
        "family_id": session_doc["family_id"],
        "csrf_token": session_doc["csrf_token"],
        "flash": session_doc.get("flash"),
        "session_created": session_doc["created_at"],
        "last_seen_at": session_doc["last_seen_at"],
        "acting": session_doc.get("acting"),
    }
    g.real_user = real
    g.session = session_meta

    acting_id = session_doc.get("acting")
    if acting_id is not None and is_admin():
        target_conn = db.open(int(acting_id))
        if target_conn is not None:
            owner_row = target_conn.execute(
                "SELECT * FROM users WHERE family_id=? AND role='owner'",
                (int(acting_id),),
            ).fetchone()
            if owner_row is not None:
                merged = dict(owner_row)
                merged["display_name"] = "Support"
                merged.update(
                    token_hash=session_doc["_id"],
                    csrf_token=session_doc["csrf_token"],
                    flash=session_doc.get("flash"),
                    session_created=session_doc["created_at"],
                    last_seen_at=session_doc["last_seen_at"],
                )
                g.user = merged
                g.acting = True
                g.acting_family = target_conn.execute(
                    "SELECT * FROM families WHERE id=?", (int(acting_id),)
                ).fetchone()
            else:
                db.open(session_doc["family_id"])
        else:
            db.open(session_doc["family_id"])

    if g.user is None:
        merged = dict(real)
        merged.update(
            token_hash=session_doc["_id"],
            csrf_token=session_doc["csrf_token"],
            flash=session_doc.get("flash"),
            session_created=session_doc["created_at"],
            last_seen_at=session_doc["last_seen_at"],
        )
        g.user = merged

    if now - session_doc["last_seen_at"] >= 3600:
        sessions.update_one({"_id": session_doc["_id"]}, {"$set": {"last_seen_at": now}})


def act_as(owner_id: int) -> None:
    """Start acting as the owner of owner_id (family_id) and rotate CSRF token."""
    new_csrf = secrets.token_urlsafe(32)
    db.mongo()["sessions"].update_one(
        {"_id": g.session["token_hash"]},
        {"$set": {"acting": int(owner_id), "csrf_token": new_csrf}},
    )
    g.session["acting"] = int(owner_id)
    g.session["csrf_token"] = new_csrf
    g.user["csrf_token"] = new_csrf


def stop_acting() -> None:
    """Stop acting as an operator and rotate CSRF token."""
    new_csrf = secrets.token_urlsafe(32)
    db.mongo()["sessions"].update_one(
        {"_id": g.session["token_hash"]},
        {"$unset": {"acting": ""}, "$set": {"csrf_token": new_csrf}},
    )
    g.session["acting"] = None
    g.session["csrf_token"] = new_csrf
    g.user["csrf_token"] = new_csrf


def start_session(user_id: int, flash: str | None = None, family_id: int | None = None) -> None:
    """Create a session in MongoDB. The cookie is set after the response is built."""
    token = secrets.token_urlsafe(32)
    now = clock.now()
    if family_id is None:
        family_id = g.user["family_id"] if g.get("user") else db.get().family_id
    db.mongo()["sessions"].insert_one({
        "_id": digest(token),
        "user_id": user_id,
        "family_id": family_id,
        "csrf_token": secrets.token_urlsafe(32),
        "flash": flash,
        "created_at": now,
        "last_seen_at": now,
    })
    g.new_session_token = token


def end_user_sessions(user_id: int, family_id: int) -> None:
    db.mongo()["sessions"].delete_many({"user_id": user_id, "family_id": family_id})


def set_flash(key: str) -> None:
    db.mongo()["sessions"].update_one(
        {"_id": g.session["token_hash"]},
        {"$set": {"flash": key}},
    )


def pop_flash() -> str | None:
    """The pending message, shown once. Called while a page is rendered."""
    if not g.get("session") or "flash_message" in g:
        return g.get("flash_message")
    key = g.session["flash"]
    g.flash_message = None
    if key:
        db.mongo()["sessions"].update_one(
            {"_id": g.session["token_hash"]},
            {"$set": {"flash": None}},
        )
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


# --- Google nonce and pending login -----------------------------------------

def issue_nonce() -> str:
    """Create a one-time nonce for a Google sign-in button; its hash lives in an HttpOnly cookie."""
    nonce = secrets.token_urlsafe(32)
    g.new_nonce_hash = digest(nonce)
    g.nonce = nonce
    return nonce


def consume_nonce(sent_nonce: str) -> bool:
    """Verify the nonce matches this browser's cookie and has never been used before."""
    g.clear_nonce_cookie = True
    cookie_hash = request.cookies.get(NONCE_COOKIE, "")
    if not sent_nonce or not cookie_hash:
        return False
    nonce_hash = digest(sent_nonce)
    if not hmac.compare_digest(nonce_hash, cookie_hash):
        return False
    try:
        db.mongo()["used_nonces"].insert_one({"_id": nonce_hash, "at": clock.now()})
    except DuplicateKeyError:
        return False
    return True


def _save_pending(identity: dict, kind: str, **extra) -> None:
    token = secrets.token_urlsafe(32)
    db.mongo()["pending_logins"].insert_one({
        "_id": digest(token),
        "sub": identity["sub"],
        "email": identity["email"],
        "name": identity["name"],
        "kind": kind,
        "expires_at": clock.now() + PENDING_LIFE,
        **extra,
    })
    g.new_pending_token = token


def _load_pending(kind: str):
    token = request.cookies.get(PENDING_COOKIE, "")
    if not token:
        return None
    doc = db.mongo()["pending_logins"].find_one({"_id": digest(token), "kind": kind})
    if doc is None or doc["expires_at"] <= clock.now():
        if doc is not None:
            db.mongo()["pending_logins"].delete_one({"_id": doc["_id"]})
        g.clear_pending_cookie = True
        return None
    return doc


def _drop_pending(doc) -> None:
    if doc is not None:
        db.mongo()["pending_logins"].delete_one({"_id": doc["_id"]})
    g.clear_pending_cookie = True


def fresh_google(credential: str) -> bool:
    """True when the Google ID token is for the signed-in person and passes verify."""
    real = g.get("real_user")
    if not real:
        return False
    nonce = request.form.get("nonce", "")
    if not consume_nonce(nonce):
        return False
    try:
        identity = google.verify(credential, nonce)
    except google.Refused:
        return False
    return hmac.compare_digest(identity["sub"], real["google_sub"])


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


def _hit(key: str, window: int) -> tuple[str, int]:
    """Record one attempt atomically in MongoDB and return (hit_id, count_in_window)."""
    now = clock.now()
    cutoff = now - window
    hit_id = secrets.token_hex(8)
    doc = db.mongo()["throttle"].find_one_and_update(
        {"_id": key},
        [
            {
                "$set": {
                    "hits": {
                        "$concatArrays": [
                            {
                                "$filter": {
                                    "input": {"$ifNull": ["$hits", []]},
                                    "as": "h",
                                    "cond": {"$gt": ["$$h.at", cutoff]},
                                }
                            },
                            [{"id": hit_id, "at": now}],
                        ]
                    },
                    "last": now,
                }
            }
        ],
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return hit_id, len(doc["hits"])


def _unhit(entries: list[tuple[str, str]]) -> None:
    col = db.mongo()["throttle"]
    for key, hit_id in entries:
        col.update_one({"_id": key}, {"$pull": {"hits": {"id": hit_id}}})


def throttle(*checks: tuple, scope: str = "") -> list[tuple[str, str]]:
    """Count a try before checking it; 429 once any limit is passed."""
    recorded = []
    for kind, value in checks:
        limit, window = LIMITS[kind]
        key = digest(f"{scope}{kind}:{value}")
        hit_id, count = _hit(key, window)
        recorded.append((key, hit_id))
        if count > limit:
            _unhit(recorded[:-1])
            abort(429)
    return recorded


def forgive(entries: list[tuple[str, str]]) -> None:
    """A successful try is not counted against anyone."""
    _unhit(entries)


# --- shared helpers ---------------------------------------------------------

def insert_user(conn, family_id: int, google_sub: str, display_name: str, email: str, role: str) -> int:
    now = clock.now()
    return conn.execute(
        "INSERT INTO users (family_id, google_sub, display_name, email, role, "
        "consent_version, consented_at, created_at) VALUES (?,?,?,?,?,?,?,?)",
        (family_id, google_sub, display_name, email, role, CONSENT_VERSION, now, now)).lastrowid


def sign_up_channel(code: str) -> str | None:
    """The channel label of a sign-up code, or None if it is not one we know."""
    found = None
    sent = code.strip().upper().encode("utf-8")
    for known, channel in current_app.config["SIGNUP_CODES"].items():
        if hmac.compare_digest(known.encode("utf-8"), sent):
            found = channel
    return found


def _needs_code(email: str) -> bool:
    if current_app.config["OPEN_SIGNUP"]:
        return False
    return (email or "").strip().lower() not in current_app.config["ADMIN_EMAILS"]


# --- sign-up, login, logout -------------------------------------------------

@bp.get("/signup")
def signup():
    code = request.args.get("code", "")[:40]
    if code:
        return redirect(url_for("auth.login", code=code), 303)
    return go("auth.login")


def _render_login(status=200, error=None, next_url=None, code="", logged_out=False):
    g.google_page = True
    nonce = issue_nonce()
    return page(
        "login.html",
        status,
        nonce=nonce,
        google_client_id=current_app.config["GOOGLE_CLIENT_ID"],
        error=error,
        next=next_url,
        code=code,
        logged_out=logged_out,
    )


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return go("home.home")
    next_url = safe_next(request.values.get("next"))
    code = (request.values.get("code") or "")[:40]
    if request.method == "POST":
        tries = throttle(("ip", client_ip()))
        nonce = request.form.get("nonce", "")
        credential = request.form.get("credential", "")
        if not consume_nonce(nonce):
            return _render_login(400, t("auth.error.google"), next_url, code)
        try:
            identity = google.verify(credential, nonce)
        except google.Refused:
            return _render_login(400, t("auth.error.google"), next_url, code)
        if is_blocked(identity["email"], identity["sub"]):
            return _render_login(403, t("auth.error.blocked"), next_url, code)
        forgive(tries)
        found = db.by_sub(identity["sub"])
        if found is not None:
            family_id, user = found
            if (user.get("email") or "").strip().lower() != identity["email"]:
                with db.tx(family_id) as conn:
                    conn.execute("UPDATE users SET email=? WHERE id=?", (identity["email"], user["id"]))
            start_session(user["id"], family_id=family_id)
            return redirect(request.script_root + next_url, 303) if next_url else go("home.home")
        _save_pending(identity, "signup", code=code, next=next_url)
        return go("auth.signup_finish")
    if g.dead_session:
        g.clear_session_cookie = True
    return _render_login(200, None, next_url, code, logged_out=g.dead_session)


@bp.route("/login/finish", methods=["GET", "POST"])
def signup_finish():
    if g.user:
        return go("home.home")
    pending = _load_pending("signup")
    if pending is None:
        return go("auth.login")
    if is_blocked(pending["email"], pending["sub"]):
        _drop_pending(pending)
        return _render_login(403, t("auth.error.blocked"))
    need_code = _needs_code(pending["email"])
    values = {
        "display_name": pending["name"],
        "family_name": "",
        "code": pending.get("code", ""),
    }
    errors = {}
    if request.method == "POST":
        values = request.form
        form = Form(request.form)
        display_name = form.text("display_name", required=True)
        family_name = form.text("family_name", required=True)
        form.ticked("consent")
        code_tries = None
        if need_code:
            code_tries = throttle(
                ("code_ip", client_ip()),
                ("code_pending", str(pending["_id"])),
                scope="signup_code:",
            )
        channel = sign_up_channel(request.form.get("code", ""))
        if need_code:
            if channel is None:
                form.fail("code", "auth.error.code")
            else:
                forgive(code_tries)
        if not form.errors:
            now = clock.now()
            created = db.create_family(
                {"name": family_name, "channel": channel or "none", "created_at": now},
                {
                    "google_sub": pending["sub"],
                    "display_name": display_name,
                    "email": pending["email"],
                    "role": "owner",
                    "consent_version": CONSENT_VERSION,
                    "consented_at": now,
                    "created_at": now,
                },
            )
            _drop_pending(pending)
            if created is None:
                found = db.by_sub(pending["sub"])
                if found is not None:
                    family_id, user = found
                    start_session(user["id"], family_id=family_id)
                    return go("home.home")
                return _render_login(409, t("auth.error.already_in_family"))
            family_id, user_id = created
            start_session(user_id, family_id=family_id)
            return go("start.start")
        errors = form.errors
    return page(
        "signup_finish.html",
        400 if errors else 200,
        email=pending["email"],
        values=values,
        errors=errors,
        need_code=need_code,
    )


@bp.post("/logout")
def logout():
    db.mongo()["sessions"].delete_one({"_id": g.session["token_hash"]})
    g.clear_session_cookie = True
    return go("public.welcome")


# --- joining with an invite -------------------------------------------------

def _invite(conn, token: str):
    return conn.execute(
        "SELECT i.family_id, f.name AS family_name, u.display_name AS owner_name FROM invites i "
        "JOIN families f ON f.id=i.family_id JOIN users u ON u.family_id=i.family_id AND u.role='owner' "
        "WHERE i.token_hash=? AND i.used_at IS NULL AND i.expires_at>?",
        (digest(token), clock.now())).fetchone()


class _Gone(Exception):
    pass


def _render_join(invite, status=200, error=None):
    g.google_page = True
    nonce = issue_nonce()
    return page(
        "join.html",
        status,
        invite=invite,
        nonce=nonce,
        google_client_id=current_app.config["GOOGLE_CLIENT_ID"],
        error=error,
    )


@bp.route("/join/<token>", methods=["GET", "POST"])
def join(token):
    if g.user:
        return page("join_logged_in.html")
    family_id = db.by_invite(digest(token))
    if family_id is None:
        throttle(("code_ip", client_ip()), scope="invite:")
        return page("join_unusable.html", 410)
    conn = db.open(family_id)
    if conn is None:
        throttle(("code_ip", client_ip()), scope="invite:")
        return page("join_unusable.html", 410)
    invite = _invite(conn, token)
    if invite is None:
        throttle(("code_ip", client_ip()), scope="invite:")
        return page("join_unusable.html", 410)
    if request.method == "POST":
        tries = throttle(("ip", client_ip()))
        nonce = request.form.get("nonce", "")
        credential = request.form.get("credential", "")
        if not consume_nonce(nonce):
            return _render_join(invite, 400, t("auth.error.google"))
        try:
            identity = google.verify(credential, nonce)
        except google.Refused:
            return _render_join(invite, 400, t("auth.error.google"))
        if is_blocked(identity["email"], identity["sub"]):
            return _render_join(invite, 403, t("auth.error.blocked"))
        forgive(tries)
        if db.by_sub(identity["sub"]) is not None:
            return page("join_already_in.html", 409)
        _save_pending(identity, "join", invite_token=token)
        return go("auth.join_finish", token=token)
    return _render_join(invite)


@bp.route("/join/<token>/finish", methods=["GET", "POST"])
def join_finish(token):
    if g.user:
        return page("join_logged_in.html")
    pending = _load_pending("join")
    if pending is None or pending.get("invite_token") != token:
        return go("auth.join", token=token)
    if is_blocked(pending["email"], pending["sub"]):
        _drop_pending(pending)
        return page("join_unusable.html", 403)
    family_id = db.by_invite(digest(token))
    if family_id is None:
        _drop_pending(pending)
        return page("join_unusable.html", 410)
    conn = db.open(family_id)
    if conn is None:
        _drop_pending(pending)
        return page("join_unusable.html", 410)
    invite = _invite(conn, token)
    if invite is None:
        _drop_pending(pending)
        return page("join_unusable.html", 410)
    values = {"display_name": pending["name"]}
    errors = {}
    if request.method == "POST":
        values = request.form
        form = Form(request.form)
        display_name = form.text("display_name", required=True)
        form.ticked("consent")
        if not form.errors:
            if db.by_sub(pending["sub"]) is not None:
                _drop_pending(pending)
                return page("join_already_in.html", 409)
            try:
                with db.tx(family_id) as tx_conn:
                    now = clock.now()
                    used = tx_conn.execute(
                        "UPDATE invites SET used_at=? WHERE token_hash=? AND used_at IS NULL AND expires_at>?",
                        (now, digest(token), now)).rowcount
                    if used != 1:
                        raise _Gone()
                    user_id = insert_user(tx_conn, invite["family_id"], pending["sub"], display_name,
                                          pending["email"], "member")
                    tx_conn.execute(
                        "UPDATE families SET second_member_at=? WHERE id=? AND second_member_at IS NULL "
                        "AND (SELECT COUNT(*) FROM users WHERE family_id=families.id)=2",
                        (now, invite["family_id"]))
                _drop_pending(pending)
                start_session(user_id, flash="flash.joined", family_id=family_id)
                return go("home.home")
            except _Gone:
                _drop_pending(pending)
                return page("join_unusable.html", 410)
            except (sqlite3.IntegrityError, DuplicateKeyError):
                _drop_pending(pending)
                return page("join_already_in.html", 409)
        errors = form.errors
    return page("join_finish.html", 400 if errors else 200, invite=invite, email=pending["email"],
                values=values, errors=errors)


# --- my account -------------------------------------------------------------

@bp.route("/account", methods=["GET", "POST"])
def account():
    values, errors = {"display_name": g.user["display_name"]}, {}
    if request.method == "POST":
        values = request.form
        form = Form(request.form)
        display_name = form.text("display_name", required=True)
        if not form.errors:
            with db.tx(g.user["family_id"]) as conn:
                conn.execute("UPDATE users SET display_name=? WHERE id=?", (display_name, g.user["id"]))
            return saved("flash.saved", "auth.account")
        errors = form.errors
    return page("account.html", 400 if errors else 200, values=values, errors=errors)
