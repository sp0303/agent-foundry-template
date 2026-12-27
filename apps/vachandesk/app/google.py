"""Google Identity Services ID token verification."""
import hmac
import threading

import jwt
from flask import current_app

JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ["https://accounts.google.com", "accounts.google.com"]
LEEWAY = 60
MAX_TOKEN_LEN = 8192

_jwk_client = None
_jwk_lock = threading.Lock()


class Refused(Exception):
    """The Google ID token was missing, malformed, or did not pass checks."""

    def __init__(self, reason="refused"):
        super().__init__(reason)
        self.reason = reason


def _jwks():
    global _jwk_client
    if _jwk_client is None:
        with _jwk_lock:
            if _jwk_client is None:
                _jwk_client = jwt.PyJWKClient(JWKS_URL, cache_keys=True, timeout=5)
    return _jwk_client


def signing_key(credential):
    """The only function that touches the network. Tests replace just this."""
    return _jwks().get_signing_key_from_jwt(credential).key


def verify(credential, nonce):
    """Verify a Google ID token and return {sub, email, name}, or raise Refused."""
    client_id = current_app.config.get("GOOGLE_CLIENT_ID", "")
    if not client_id:
        raise Refused("unconfigured")
    if not isinstance(credential, str) or not credential or len(credential) > MAX_TOKEN_LEN:
        raise Refused("missing")
    if not isinstance(nonce, str) or not nonce:
        raise Refused("nonce")
    try:
        header = jwt.get_unverified_header(credential)
    except jwt.PyJWTError:
        raise Refused("header") from None
    if header.get("alg") != "RS256":
        raise Refused("alg")
    try:
        key = signing_key(credential)
    except Exception:
        raise Refused("key") from None
    try:
        claims = jwt.decode(
            credential,
            key,
            algorithms=["RS256"],
            audience=client_id,
            issuer=ISSUERS,
            leeway=LEEWAY,
            options={"require": ["exp", "sub", "aud", "iss"]},
        )
    except jwt.PyJWTError:
        raise Refused("claims") from None
    if claims.get("email_verified") is not True:
        raise Refused("email_verified")
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise Refused("sub")
    email = claims.get("email")
    if not isinstance(email, str) or not email.strip():
        raise Refused("email")
    tok_nonce = claims.get("nonce")
    if not isinstance(tok_nonce, str) or not tok_nonce:
        raise Refused("nonce")
    if not hmac.compare_digest(tok_nonce.encode("utf-8"), nonce.encode("utf-8")):
        raise Refused("nonce")
    name = claims.get("name")
    return {
        "sub": sub.strip(),
        "email": email.strip().lower(),
        "name": name.strip() if isinstance(name, str) else "",
    }
