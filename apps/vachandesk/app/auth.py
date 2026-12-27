"""Sessions, CSRF, throttle, sign-up, login, recovery and passwords."""
import hashlib
import hmac
import ipaddress
import re
import secrets

from flask import abort, current_app, g, request
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from werkzeug.security import check_password_hash, generate_password_hash

from . import clock, db

SESSION_COOKIE = "ws_session"
ANON_COOKIE = "ws_anon"
DEVICE_COOKIE = "ws_device"
DEVICE_LIFE = 365 * 86400
IDLE = 30 * 86400
TOTAL = 90 * 86400
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
LOGIN_NAME = re.compile(r"[a-z0-9._-]{3,30}")


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def same(a, b):
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


# ---- sessions --------------------------------------------------------------

def _session_dict(doc):
    if doc is None:
        return None
    return {
        "token_hash": doc["_id"],
        "workspace_id": doc["workspace_id"],
        "csrf_token": doc["csrf_token"],
        "flash": doc.get("flash"),
        "created_at": doc["created_at"],
        "last_seen_at": doc["last_seen_at"],
    }


def read_session():
    """The signed-in session row, or None. Never writes."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    doc = db.mongo()["sessions"].find_one({"_id": digest(token)})
    if doc is None:
        return None
    now = clock.now()
    if now - doc["last_seen_at"] >= IDLE or now - doc["created_at"] >= TOTAL:
        return None
    return _session_dict(doc)


def keep_session(session):
    """The only writes a GET makes: last seen (hourly) and the week-4 stamp."""
    now = clock.now()
    if now - session["last_seen_at"] >= 3600:
        db.mongo()["sessions"].update_one(
            {"_id": session["token_hash"]},
            {"$set": {"last_seen_at": now}},
        )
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


def start_session(response, workspace_id, password_hash):
    """Inside no transaction. Also ends whatever session the browser had.

    `password_hash` is what the person was checked against or has just set. False, and no
    session, when it is no longer the stored one: someone changed it in between.
    """
    token = secrets.token_urlsafe(32)
    now = clock.now()
    old = request.cookies.get(SESSION_COOKIE)
    database = db.mongo()
    try:
        with db.tx(workspace_id, database=database) as conn:
            if _stored_hash(conn, workspace_id) != password_hash:
                return False
            if old:
                database["sessions"].delete_one({"_id": digest(old)})
            database["sessions"].insert_one({
                "_id": digest(token),
                "workspace_id": workspace_id,
                "csrf_token": secrets.token_urlsafe(32),
                "flash": None,
                "created_at": now,
                "last_seen_at": now,
            })
            device = _remember_device(database, workspace_id, now)
    except db.Missing:
        return False
    set_cookie(response, SESSION_COOKIE, token, max_age=TOTAL)
    if device:
        set_cookie(response, DEVICE_COOKIE, device, max_age=DEVICE_LIFE)
    return True


def _stored_hash(conn, workspace_id):
    row = conn.execute("SELECT password_hash FROM workspaces WHERE id=?", (workspace_id,)).fetchone()
    return row["password_hash"] if row else None


def _device_hash():
    token = request.cookies.get(DEVICE_COOKIE)
    return digest(token) if token else ""


def _remember_device(database, workspace_id, now):
    """A new device cookie value, or None when this browser already holds one for the workspace."""
    existing_hash = _device_hash()
    devices = database["devices"]
    if existing_hash and devices.find_one({"_id": existing_hash, "workspace_id": workspace_id}, {"_id": 1}):
        return None
    token = secrets.token_urlsafe(32)
    new_hash = digest(token)
    devices.insert_one({"_id": new_hash, "workspace_id": workspace_id, "created_at": now})
    old = list(
        devices.find({"workspace_id": workspace_id, "_id": {"$ne": new_hash}}, {"_id": 1})
        .sort([("created_at", -1)])
        .skip(19)
    )
    if old:
        devices.delete_many({"_id": {"$in": [d["_id"] for d in old]}})
    return token


def set_cookie(response, name, value, max_age=None):
    cfg = current_app.config
    response.set_cookie(name, value, max_age=max_age, httponly=True, samesite="Lax",
                        secure=cfg["HTTPS"], path=cfg["URL_PREFIX"] or "/")


def drop_cookie(response):
    cfg = current_app.config
    response.delete_cookie(SESSION_COOKIE, path=cfg["URL_PREFIX"] or "/",
                           secure=cfg["HTTPS"], httponly=True, samesite="Lax")


def end_session(session):
    db.mongo()["sessions"].delete_one({"_id": session["token_hash"]})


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


def login_attempt(name):
    """A browser that has signed in to this business before is counted on its own, so failures
    from elsewhere cannot lock it out."""
    device_hash = _device_hash()
    if device_hash:
        ws = db.by_login(name)
        if ws and db.mongo()["devices"].find_one(
            {"_id": device_hash, "workspace_id": ws["id"]}, {"_id": 1}
        ):
            return throttle([(_hashed("device", device_hash), 8, 900)])
    ip = client_ip()
    return throttle([(_hashed("name-ip", name, ip), 8, 900), (_hashed("ip", ip), 60, 900),
                     (_hashed("name", name), 50, 3600)])


def recovery_attempt(name):
    """Separate from sign-in. No limit by name alone: the code is too long to guess, and such a
    limit would let a stranger keep the owner from using it."""
    ip = client_ip()
    return throttle([(_hashed("recover-name-ip", name, ip), 8, 900),
                     (_hashed("recover-ip", ip), 60, 900)])


def confirm_attempt(session):
    """A password typed by someone already signed in: counted for that session only."""
    return throttle([(_hashed("confirm", session["token_hash"]), 8, 900)])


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
    """(workspace id, recovery code, password hash), or None when the login name is taken."""
    code = new_recovery_code()
    hashed = hash_password(password)
    wid = db.create_workspace({
        "login_name": login_name,
        "password_hash": hashed,
        "recovery_hash": recovery_digest(code),
        "channel": channel,
        "created_at": clock.now(),
    })
    if wid is None:
        return None
    return wid, code, hashed


DISABLED = "!"  # no password or code matches it; only the operator's reset opens the account


def check_login(login_name, password):
    """(workspace id, the hash it matched), or None. Unknown names cost the same as wrong
    passwords, and so does an account the operator has disabled."""
    row = db.by_login(login_name)
    stored = row["password_hash"] if row and row["password_hash"] != DISABLED else None
    ok = check_password_hash(stored or _dummy_hash(), password)
    return (row["id"], stored) if stored and ok else None


def password_matches(workspace_id, password):
    """The hash the password matched, or None."""
    stored = _stored_hash(db.get(), workspace_id)
    if not stored or stored == DISABLED:
        return None
    return stored if check_password_hash(stored, password) else None


def recover(login_name, code, password):
    """(workspace id, new code, new hash) after ending all sessions, or None."""
    fresh = new_recovery_code()
    hashed = hash_password(password)
    found = db.by_login(login_name)
    if not found:
        same(recovery_digest(code), digest(""))
        return None
    database = db.mongo()
    try:
        with db.tx(found["id"], database=database) as conn:
            row = conn.execute(
                "SELECT id, recovery_hash FROM workspaces WHERE id=?",
                (found["id"],),
            ).fetchone()
            ok = same(recovery_digest(code), row["recovery_hash"] if row else digest(""))
            if not row or not ok:
                return None
            conn.execute(
                "UPDATE workspaces SET password_hash=?, recovery_hash=? WHERE id=?",
                (hashed, recovery_digest(fresh), row["id"]),
            )
            end_all(row["id"], database)
    except db.Missing:
        return None
    return row["id"], fresh, hashed


def end_all(workspace_id, database=None):
    """Sign every browser out and forget the devices."""
    database = database if database is not None else db.mongo()
    database["sessions"].delete_many({"workspace_id": workspace_id})
    database["devices"].delete_many({"workspace_id": workspace_id})


def still_checked(conn, session, password_hash):
    """Inside a write transaction: the session still exists and the password that was checked a
    moment ago is still the stored one."""
    alive = db.mongo()["sessions"].find_one({"_id": session["token_hash"]}, {"_id": 1})
    return bool(alive) and _stored_hash(conn, session["workspace_id"]) == password_hash


def change_password(session, password, checked):
    hashed = hash_password(password)
    wid = session["workspace_id"]
    database = db.mongo()
    with db.tx(wid, database=database) as conn:
        if not still_checked(conn, session, checked):
            return False
        conn.execute("UPDATE workspaces SET password_hash=? WHERE id=?", (hashed, wid))
        database["sessions"].delete_many(
            {"workspace_id": wid, "_id": {"$ne": session["token_hash"]}}
        )
        database["devices"].delete_many(
            {"workspace_id": wid, "_id": {"$ne": _device_hash()}}
        )
    return True


def replace_recovery_code(session, checked):
    """The new code, or None."""
    code = new_recovery_code()
    wid = session["workspace_id"]
    with db.tx(wid) as conn:
        if not still_checked(conn, session, checked):
            return None
        conn.execute(
            "UPDATE workspaces SET recovery_hash=? WHERE id=?",
            (recovery_digest(code), wid),
        )
    return code
