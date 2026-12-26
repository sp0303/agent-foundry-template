"""Client link tokens: derived from a key file, only their hash is stored."""
import base64
import hashlib
import hmac
import os
import re
import secrets

from flask import current_app

from . import db

TOKEN = re.compile(r"[a-z2-7]{26}")


def key_path(data_dir):
    return os.path.join(data_dir, "link.key")


def load_key(data_dir):
    try:
        with open(key_path(data_dir), "rb") as handle:
            key = handle.read()
    except FileNotFoundError:
        return None
    return key if len(key) == 32 else None


def create_key(data_dir):
    handle = os.open(key_path(data_dir), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, "wb") as out:
        out.write(secrets.token_bytes(32))


def derive(key, nonce):
    digest = hmac.new(key, nonce.encode(), hashlib.sha256).digest()
    return base64.b32encode(digest).decode().lower()[:26]


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new():
    """(nonce, hash) for a link about to be sent."""
    key = load_key(current_app.config["DATA_DIR"])
    if key is None:
        raise RuntimeError("link.key is missing; run `flask --app app init`")
    nonce = secrets.token_hex(16)
    return nonce, token_hash(derive(key, nonce))


def url(item):
    """The full client link, or None when the key no longer matches what was sent."""
    key = load_key(current_app.config["DATA_DIR"])
    if key is None or not item.get("link_nonce"):
        return None
    token = derive(key, item["link_nonce"])
    if not hmac.compare_digest(token_hash(token), item["link_hash"]):
        return None
    return f"{current_app.config['PUBLIC_URL']}/c/{token}"


def find(token):
    """(item id, workspace id) for a token, or None."""
    if not TOKEN.fullmatch(token):
        return None
    row = db.get().execute("SELECT id, workspace_id FROM items WHERE link_hash=?",
                           (token_hash(token),)).fetchone()
    return (row["id"], row["workspace_id"]) if row else None
