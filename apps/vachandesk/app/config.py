"""Settings from the environment, checked once at start-up."""
import json
import os
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .brand import NAME

DEFAULTS = {
    "DATA_DIR": "./data",
    "MONGO_URL": "mongodb://127.0.0.1:27017",
    "MONGO_DB": NAME.lower(),
    "PUBLIC_URL": "http://localhost:8000",
    "PROXY_HOPS": "0",
    "BIND": "127.0.0.1:8000",
    "WEB_WORKERS": "2",
    "WEB_THREADS": "4",
    "APP_TZ": "Asia/Kolkata",
    "OPEN_SIGNUP": "1",
    "SIGNUP_CODES": "",
    "PLANS_JSON": '{"free":{"projects":50,"extras":1000}}',
    "OPERATOR_NAME": "",
    "OPERATOR_CONTACT": "",
    "BACKUP_DAYS": "7",
    "GOOGLE_CLIENT_ID": "",
    "ADMIN_EMAILS": "",
    "GEMINI_API_KEY": "",
    "GEMINI_TEXT_MODEL": "gemini-3.1-flash-lite",
    "GEMINI_SPEECH_MODEL": "gemini-3.8-flash-lite-tts",
    "GEMINI_LIVE_MODEL": "gemini-3.8-live",
    "CHAT_DAILY": "100",
    "VOICE_SECONDS_DAILY": "300",
    "LIVE_STARTS_DAILY": "8",
}


class ConfigError(SystemExit):
    """Stops start-up with a one-line reason."""


def _bad(name, why):
    raise ConfigError(f"config: {name} {why}")


def _int(raw, name, low, high):
    try:
        value = int(str(raw[name]))
    except ValueError:
        _bad(name, "must be a whole number")
    if not low <= value <= high:
        _bad(name, f"must be between {low} and {high}")
    return value


def _codes(text):
    codes = {}
    for pair in filter(None, (p.strip() for p in text.split(","))):
        code, sep, channel = pair.partition(":")
        if not sep or not re.fullmatch(r"[A-Za-z0-9-]{4,40}", code):
            _bad("SIGNUP_CODES", "must be CODE:channel pairs; codes are 4-40 letters, digits or -")
        if not re.fullmatch(r"[a-z0-9-]{1,30}", channel) or channel == "none":
            _bad("SIGNUP_CODES", "channel labels are 1-30 of a-z 0-9 -, and 'none' is reserved")
        codes[code.upper()] = channel
    return codes


def _emails(text):
    return frozenset(e.strip().lower() for e in text.split(",") if e.strip())


def _plans(text):
    try:
        plans = json.loads(text)
        assert isinstance(plans, dict) and "free" in plans
        for limits in plans.values():
            assert isinstance(limits, dict)
            limits.setdefault("clients", 200)
            limits.setdefault("versions", 50)
            for key in ("projects", "extras", "clients", "versions"):
                assert type(limits[key]) is int and limits[key] >= 0
    except (ValueError, KeyError, AssertionError, RecursionError):
        _bad("PLANS_JSON", 'must look like {"free":{"projects":50,"extras":1000}}')
    return plans


def load(overrides=None, environ=None):
    environ = os.environ if environ is None else environ
    raw = {name: environ.get(name, default) for name, default in DEFAULTS.items()}
    raw.update(overrides or {})

    url = urlsplit(str(raw["PUBLIC_URL"]).strip())
    if url.scheme not in ("http", "https") or not url.netloc or url.query or url.fragment:
        _bad("PUBLIC_URL", "must be an address like https://example.com or https://example.com/app")
    prefix = url.path.rstrip("/")
    try:
        ZoneInfo(raw["APP_TZ"])
    except Exception:
        _bad("APP_TZ", "is not a known time zone")
    if str(raw["OPEN_SIGNUP"]) not in ("0", "1"):
        _bad("OPEN_SIGNUP", "must be 0 or 1")
    if ":" not in str(raw["BIND"]) and not str(raw["BIND"]).startswith("unix:"):
        _bad("BIND", "must be host:port")

    mongo_url = str(raw["MONGO_URL"]).strip()
    if not mongo_url.startswith(("mongodb://", "mongodb+srv://")):
        _bad("MONGO_URL", "must start with mongodb:// or mongodb+srv://")
    mongo_db = str(raw["MONGO_DB"]).strip()
    if not mongo_db or len(mongo_db) > 63 or any(c in mongo_db for c in ' /\\."$\0'):
        _bad("MONGO_DB", "is not a valid database name")

    cfg = dict(raw)
    cfg.update(
        DATA_DIR=os.path.abspath(str(raw["DATA_DIR"])),
        MONGO_URL=mongo_url,
        MONGO_DB=mongo_db,
        PUBLIC_URL=f"{url.scheme}://{url.netloc}{prefix}",
        URL_PREFIX=prefix,
        HTTPS=url.scheme == "https",
        PROXY_HOPS=_int(raw, "PROXY_HOPS", 0, 10),
        WEB_WORKERS=_int(raw, "WEB_WORKERS", 1, 64),
        WEB_THREADS=_int(raw, "WEB_THREADS", 1, 64),
        BACKUP_DAYS=_int(raw, "BACKUP_DAYS", 1, 3650),
        OPEN_SIGNUP=str(raw["OPEN_SIGNUP"]) == "1",
        SIGNUP_CODES=_codes(str(raw["SIGNUP_CODES"])),
        PLANS=_plans(str(raw["PLANS_JSON"])),
        GOOGLE_CLIENT_ID=str(raw["GOOGLE_CLIENT_ID"]).strip(),
        ADMIN_EMAILS=_emails(str(raw["ADMIN_EMAILS"])),
        GEMINI_API_KEY=str(raw["GEMINI_API_KEY"]).strip(),
        GEMINI_TEXT_MODEL=str(raw["GEMINI_TEXT_MODEL"]).strip(),
        GEMINI_SPEECH_MODEL=str(raw["GEMINI_SPEECH_MODEL"]).strip(),
        GEMINI_LIVE_MODEL=str(raw["GEMINI_LIVE_MODEL"]).strip(),
        CHAT_DAILY=_int(raw, "CHAT_DAILY", 0, 100000),
        VOICE_SECONDS_DAILY=_int(raw, "VOICE_SECONDS_DAILY", 0, 86400),
        LIVE_STARTS_DAILY=_int(raw, "LIVE_STARTS_DAILY", 0, 1000),
    )
    return cfg
