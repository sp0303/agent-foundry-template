"""Google ID token verification (Google Identity Services)."""
import hmac

import jwt
from flask import current_app

GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ["https://accounts.google.com", "accounts.google.com"]
_jwk_client = jwt.PyJWKClient(GOOGLE_JWKS_URL, cache_keys=True, timeout=5)


class Refused(Exception):
    """The Google ID token was missing, invalid, expired, or did not match."""


def signing_key(credential: str):
    """The only function that touches the network; tests replace this."""
    return _jwk_client.get_signing_key_from_jwt(credential).key


def verify(credential: str, nonce: str) -> dict:
    """Verify a Google ID token and return {sub, email, name}. Raises Refused."""
    if not isinstance(credential, str) or not credential or not isinstance(nonce, str) or not nonce:
        raise Refused("missing credential or nonce")
    client_id = current_app.config.get("GOOGLE_CLIENT_ID", "")
    if not client_id:
        raise Refused("google login is not configured")
    try:
        header = jwt.get_unverified_header(credential)
        if header.get("alg") != "RS256":
            raise Refused("unsupported algorithm")
        key = signing_key(credential)
        claims = jwt.decode(
            credential,
            key,
            algorithms=["RS256"],
            audience=client_id,
            issuer=ISSUERS,
            leeway=60,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except Refused:
        raise
    except Exception:
        raise Refused("invalid token") from None

    if claims.get("email_verified") is not True:
        raise Refused("email not verified")
    sub = claims.get("sub")
    email = claims.get("email")
    tok_nonce = claims.get("nonce")
    if not isinstance(sub, str) or not sub:
        raise Refused("missing sub")
    if not isinstance(email, str) or not email.strip():
        raise Refused("missing email")
    if not isinstance(tok_nonce, str) or not tok_nonce or not hmac.compare_digest(tok_nonce, nonce):
        raise Refused("nonce mismatch")
    name = claims.get("name")
    return {
        "sub": sub,
        "email": email.strip().lower(),
        "name": name.strip()[:120] if isinstance(name, str) else "",
    }
