"""Sessions, CSRF, Google nonce, throttle, sign-in, admin acting and blocking."""
import hashlib
import hmac
import ipaddress
import secrets

from flask import abort, current_app, g, request
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from . import clock, db, google

SESSION_COOKIE = "ws_session"
ANON_COOKIE = "ws_anon"
NONCE_COOKIE = "ws_nonce"
IDLE = 30 * 86400
TOTAL = 90 * 86400
NONCE_LIFE = 600


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def same(a, b):
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


# ---- sessions --------------------------------------------------------------

def _session_dict(doc):
    if doc is None:
        return None
    email = (doc.get("email") or "").strip().lower()
    return {
        "token_hash": doc["_id"],
        "workspace_id": doc["workspace_id"],
        "email": email,
        "acting": doc.get("acting"),
        "csrf_token": doc["csrf_token"],
        "flash": doc.get("flash"),
        "created_at": doc["created_at"],
        "last_seen_at": doc["last_seen_at"],
    }


def _is_blocked(email, sub=None, database=None):
    addr = (email or "").strip().lower()
    sub_val = (sub or "").strip()
    clauses = []
    if addr:
        clauses.append({"_id": addr})
    if sub_val:
        clauses.append({"sub": sub_val})
    if not clauses:
        return False
    database = database if database is not None else db.mongo()
    query = clauses[0] if len(clauses) == 1 else {"$or": clauses}
    return bool(database["blocked"].find_one(query, {"_id": 1}))


def read_session():
    """The signed-in session dict, or None. Never writes."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    database = db.mongo()
    doc = database["sessions"].find_one({"_id": digest(token)})
    if doc is None:
        return None
    now = clock.now()
    if now - doc["last_seen_at"] >= IDLE or now - doc["created_at"] >= TOTAL:
        return None
    session = _session_dict(doc)
    sub = doc.get("google_sub") or doc.get("sub")
    if not sub:
        ws_doc = database["workspaces"].find_one({"_id": session["workspace_id"]}, {"google_sub": 1})
        sub = ws_doc.get("google_sub") if ws_doc else None
    if _is_blocked(session["email"], sub=sub, database=database):
        return None
    return session


def keep_session(session):
    """The only writes a GET makes: last seen (hourly) and the week-4 stamp."""
    now = clock.now()
    if now - session["last_seen_at"] >= 3600:
        db.mongo()["sessions"].update_one(
            {"_id": session["token_hash"]},
            {"$set": {"last_seen_at": now}},
        )
    if g.get("acting"):
        return
    row = db.get().execute(
        "SELECT created_at, week4_active_at FROM workspaces WHERE id=?",
        (session["workspace_id"],),
    ).fetchone()
    if row is None:
        return
    age = now - row["created_at"]
    if row["week4_active_at"] is None and 21 * 86400 <= age < 28 * 86400:
        with db.tx(session["workspace_id"]) as tx_conn:
            tx_conn.execute(
                "UPDATE workspaces SET week4_active_at=? "
                "WHERE id=? AND week4_active_at IS NULL",
                (now, session["workspace_id"]),
            )


def _start_session(response, workspace_id, email):
    token = secrets.token_urlsafe(32)
    now = clock.now()
    old = request.cookies.get(SESSION_COOKIE)
    database = db.mongo()
    if old:
        database["sessions"].delete_one({"_id": digest(old)})
    database["sessions"].insert_one({
        "_id": digest(token),
        "workspace_id": workspace_id,
        "email": email.strip().lower(),
        "csrf_token": secrets.token_urlsafe(32),
        "flash": None,
        "created_at": now,
        "last_seen_at": now,
    })
    set_cookie(response, SESSION_COOKIE, token, max_age=TOTAL)


def set_cookie(response, name, value, max_age=None):
    cfg = current_app.config
    response.set_cookie(name, value, max_age=max_age, httponly=True, samesite="Lax",
                        secure=cfg["HTTPS"], path=cfg["URL_PREFIX"] or "/")


def drop_cookie(response, name=SESSION_COOKIE):
    cfg = current_app.config
    response.delete_cookie(name, path=cfg["URL_PREFIX"] or "/",
                           secure=cfg["HTTPS"], httponly=True, samesite="Lax")


def end_session(session):
    db.mongo()["sessions"].delete_one({"_id": session["token_hash"]})


def end_all(workspace_id, database=None):
    """Sign every browser out of a workspace."""
    database = database if database is not None else db.mongo()
    database["sessions"].delete_many({"workspace_id": workspace_id})


def end_email(email, database=None):
    """Sign out every session belonging to an email address."""
    database = database if database is not None else db.mongo()
    database["sessions"].delete_many({"email": email.strip().lower()})


def flash(message):
    """One pending message, shown on the next page. 'key' or 'key:number'."""
    db.mongo()["sessions"].update_one(
        {"_id": g.session["token_hash"]},
        {"$set": {"flash": message}},
    )


def take_flash():
    session = g.get("session")
    if not session or not session["flash"] or request.method != "GET":
        return None
    db.mongo()["sessions"].update_one(
        {"_id": session["token_hash"]},
        {"$set": {"flash": None}},
    )
    key, _, argument = session["flash"].partition(":")
    session["flash"] = None
    return key, argument


# ---- admin, acting, blocking ----------------------------------------------

def is_admin():
    """True when signed in and the email is in ADMIN_EMAILS. Checked every request."""
    session = g.get("session")
    if not session:
        return False
    email = (session.get("email") or "").strip().lower()
    return bool(email) and email in current_app.config["ADMIN_EMAILS"]


def who():
    """Identity of the signed-in person."""
    session = g.get("session")
    if not session:
        return None
    acting = bool(g.get("acting"))
    owner_id = g.store.workspace_id if "store" in g else session["workspace_id"]
    email = (session.get("email") or "").strip().lower()
    return {
        "email": email,
        "owner_id": owner_id,
        "person_id": email or owner_id,
        "admin": is_admin(),
        "acting": acting,
    }


def act_as(owner_id):
    """Store acting owner_id on the session document and rotate its CSRF token."""
    session = g.get("session")
    if not session or not is_admin():
        abort(404)
    new_csrf = secrets.token_urlsafe(32)
    db.mongo()["sessions"].update_one(
        {"_id": session["token_hash"]},
        {"$set": {"acting": int(owner_id), "csrf_token": new_csrf}},
    )
    session["acting"] = int(owner_id)
    session["csrf_token"] = new_csrf
    g.acting = True


def stop_acting():
    """Remove acting from the session document and rotate its CSRF token."""
    session = g.get("session")
    if not session:
        return
    new_csrf = secrets.token_urlsafe(32)
    db.mongo()["sessions"].update_one(
        {"_id": session["token_hash"]},
        {"$unset": {"acting": ""}, "$set": {"csrf_token": new_csrf}},
    )
    session["acting"] = None
    session["csrf_token"] = new_csrf
    g.acting = False


def set_blocked(email, blocked, sub=None):
    """Block or unblock an email address (and optionally Google sub). Blocking ends all of that person's sessions."""
    addr = email.strip().lower()
    database = db.mongo()
    if blocked:
        doc = {"_id": addr, "at": clock.now()}
        if sub:
            doc["sub"] = sub.strip()
        database["blocked"].replace_one({"_id": addr}, doc, upsert=True)
        end_email(addr, database=database)
    else:
        database["blocked"].delete_one({"_id": addr})


# ---- CSRF & Google nonce ---------------------------------------------------

def _split_anon(raw):
    if not raw:
        return "", ""
    csrf, _, nonce_hash = raw.partition(".")
    return csrf, nonce_hash


def csrf_token():
    if g.get("session"):
        return g.session["csrf_token"]
    raw = g.get("new_anon") or request.cookies.get(ANON_COOKIE, "")
    token, _nonce = _split_anon(raw)
    if not token:
        token = secrets.token_urlsafe(32)
        g.new_anon = token
    return token


def check_csrf():
    sent = request.form.get("csrf", "")
    if g.session:
        wanted = g.session["csrf_token"]
    else:
        wanted, _nonce = _split_anon(request.cookies.get(ANON_COOKIE, ""))
    if not wanted or not sent or not same(sent, wanted):
        abort(400, "csrf")


def issue_nonce():
    """Create a one-time nonce and store its hash in the HttpOnly cookie."""
    nonce = secrets.token_urlsafe(24)
    nonce_hash = digest(nonce)
    if g.get("session"):
        g.new_nonce = nonce_hash
    else:
        token = csrf_token()
        g.new_anon = f"{token}.{nonce_hash}"
    return nonce


def take_nonce(sent_nonce):
    """Return sent_nonce if it matches this browser's cookie and has not been used yet."""
    if not sent_nonce or not isinstance(sent_nonce, str):
        return None
    if g.get("session"):
        cookie_hash = request.cookies.get(NONCE_COOKIE, "")
        g.drop_nonce = True
    else:
        token, cookie_hash = _split_anon(request.cookies.get(ANON_COOKIE, ""))
        if token:
            g.new_anon = token
    if not cookie_hash:
        return None
    nonce_hash = digest(sent_nonce)
    if not same(nonce_hash, cookie_hash):
        return None
    try:
        db.mongo()["used_nonces"].insert_one({"_id": nonce_hash, "at": clock.now()})
    except DuplicateKeyError:
        return None
    return sent_nonce


# ---- throttle --------------------------------------------------------------

def _hashed(*parts):
    return digest("\x00".join(parts))


def client_ip():
    """The address a limit is counted against. One IPv6 household or host holds a whole /64."""
    raw = request.remote_addr or "?"
    try:
        address = ipaddress.ip_address(raw.split("%")[0])
    except ValueError:
        return raw
    if address.version == 4:
        return str(address)
    if address.ipv4_mapped:
        return str(address.ipv4_mapped)
    return str(ipaddress.ip_network((int(address) >> 64 << 64, 64)))


def _hit(col, key, limit, window, now):
    """Atomically drop expired hits and add one if there is room. Returns hit_id or None."""
    cutoff = now - window
    hit_id = secrets.token_hex(8)
    pipeline = [
        {
            "$set": {
                "_kept": {
                    "$filter": {
                        "input": {"$ifNull": ["$hits", []]},
                        "as": "h",
                        "cond": {"$gt": ["$$h.at", cutoff]},
                    }
                }
            }
        },
        {
            "$set": {
                "hits": {
                    "$cond": [
                        {"$lt": [{"$size": "$_kept"}, limit]},
                        {"$concatArrays": ["$_kept", [{"id": hit_id, "at": now}]]},
                        "$_kept",
                    ]
                },
                "last": {
                    "$cond": [
                        {"$lt": [{"$size": "$_kept"}, limit]},
                        {"$max": [{"$ifNull": ["$last", 0]}, now]},
                        {"$ifNull": ["$last", 0]},
                    ]
                },
            }
        },
        {"$unset": "_kept"},
    ]
    for attempt in range(2):
        try:
            doc = col.find_one_and_update(
                {"_id": key},
                pipeline,
                upsert=True,
                return_document=ReturnDocument.AFTER,
            )
            break
        except DuplicateKeyError:
            if attempt == 1:
                raise
    return hit_id if any(h["id"] == hit_id for h in doc.get("hits", [])) else None


def throttle(rules):
    """Count this try against each (key, limit, window). 429 when one is full.

    Returns (key, hit_id) pairs so a success can be forgotten.
    """
    now = clock.now()
    col = db.mongo()["throttle"]
    added = []
    for key, limit, window in rules:
        hit_id = _hit(col, key, limit, window, now)
        if hit_id is None:
            forget(added)
            abort(429)
        added.append((key, hit_id))
    return added


def forget(ids):
    if not ids:
        return
    col = db.mongo()["throttle"]
    for key, hit_id in ids:
        col.update_one({"_id": key}, {"$pull": {"hits": {"id": hit_id}}})


def login_attempt():
    """60 sign-in attempts per address in 15 minutes."""
    return throttle([(_hashed("ip", client_ip()), 60, 900)])


def question_attempt(item_id):
    throttle([(_hashed("q-item", str(item_id)), 10, 3600), (_hashed("q-ip", client_ip()), 60, 3600)])


# ---- Google sign-in & codes ------------------------------------------------

def channel_for(code):
    """The label for a sign-up code, or None when no such code."""
    found = None
    wanted = code.strip().upper()
    if not wanted:
        return None
    for known, channel in current_app.config["SIGNUP_CODES"].items():
        if same(wanted, known):
            found = channel
    return found


def sign_in(response, profile, channel):
    """Sign in by Google profile. Returns workspace_id, or None when a code is needed."""
    email = profile["email"].strip().lower()
    sub = profile["sub"]
    owner_name = profile.get("name") or ""
    if _is_blocked(email, sub=sub):
        return None
    found = db.by_sub(sub)
    if found is None:
        needs_code = not current_app.config["OPEN_SIGNUP"]
        is_admin_email = email in current_app.config["ADMIN_EMAILS"]
        if needs_code and not is_admin_email and not channel:
            return None
        wid = db.create_workspace({
            "google_sub": sub,
            "email": email,
            "owner_name": owner_name,
            "channel": channel or "none",
            "created_at": clock.now(),
        })
        if wid is None:
            found = db.by_sub(sub)
            if found is None:
                return None
            wid = found["id"]
    else:
        wid = found["id"]
    with db.tx(wid) as conn:
        conn.execute(
            "UPDATE workspaces SET email=?, owner_name=? WHERE id=?",
            (email, owner_name, wid),
        )
    _start_session(response, wid, email)
    return wid


def fresh_google(credential):
    """True when the token is for the signed-in owner and passes verify."""
    session = g.get("session")
    if not session:
        return False
    workspace = g.get("workspace")
    if not workspace:
        return False
    nonce = take_nonce(request.form.get("nonce", ""))
    if not nonce:
        return False
    try:
        profile = google.verify(credential, nonce)
    except google.Refused:
        return False
    if profile["sub"] != workspace["google_sub"]:
        return False
    if _is_blocked(profile["email"], sub=profile["sub"]):
        return False
    return True
