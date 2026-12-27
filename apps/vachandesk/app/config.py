"""Settings from the environment, checked once at start-up."""
import ipaddress
import json
import os
import re
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

DEFAULTS = {
    "DATA_DIR": "./data",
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
    "AI_PROVIDER": "",
    "AI_MODEL": "",
    "AI_API_KEY": "",
    "AI_COMPANY": "",
    "AI_COUNTRY": "",
    "AI_RETENTION": "",
    "AI_WORKSPACE_DAILY": "10",
    "AI_MONTHLY_BUDGET_INR": "500",
    "AI_MAX_COST_INR": "5",
    "AI_TIMEOUT_S": "40",
}
AI_PROVIDERS = ("anthropic", "fake")
AI_REQUIRED = ("AI_MODEL", "AI_API_KEY", "AI_COMPANY", "AI_COUNTRY", "AI_RETENTION")

# Not an environment variable: only create_app(config) can change it (tests use a cheap hash).
INTERNAL = {"PASSWORD_HASH_METHOD": "scrypt:32768:8:3"}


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


def is_loopback(host):
    """A name or address that means this computer only."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host or "").is_loopback
    except ValueError:
        return False


def _money(raw, name):
    try:
        value = Decimal(str(raw[name]).strip())
    except InvalidOperation:
        value = None
    if value is None or not value.is_finite() or not 0 < value <= 10 ** 9:
        _bad(name, "must be an amount above zero")
    return value


def _ai(raw, url, cfg):
    """The AI_* settings. AI_ON is true only when everything it needs is there. A message never
    repeats a value, so it cannot print the key."""
    provider = str(raw["AI_PROVIDER"]).strip()
    off = {"AI_PROVIDER": provider, "AI_ON": False, "AI_MISSING": []}
    if not provider:
        return off
    if provider not in AI_PROVIDERS:
        _bad("AI_PROVIDER", "must be empty, anthropic or fake")
    values = {name: str(raw[name]).strip() for name in AI_REQUIRED}
    if values["AI_MODEL"] and not re.fullmatch(r"[A-Za-z0-9._:-]{1,100}", values["AI_MODEL"]):
        _bad("AI_MODEL", "must be a model name: letters, digits, . _ : -")
    if values["AI_API_KEY"] and not re.fullmatch(r"[!-~]{1,500}", values["AI_API_KEY"]):
        _bad("AI_API_KEY", "must be printable characters with no spaces")
    for name, limit in (("AI_COMPANY", 80), ("AI_COUNTRY", 80), ("AI_RETENTION", 300)):
        if len(values[name]) > limit or not (values[name] + "x").isprintable():
            _bad(name, f"must be one line of at most {limit} characters")
    if provider == "fake":
        # It must never run where a real person could take its made-up drafts for real ones.
        bind_host = str(raw["BIND"]).rpartition(":")[0].strip("[]")
        if url.scheme != "http" or not is_loopback(url.hostname):
            _bad("AI_PROVIDER", "fake needs PUBLIC_URL to be http on localhost, 127.0.0.1 or [::1]")
        if not is_loopback(bind_host):
            _bad("AI_PROVIDER", "fake needs BIND to be a loopback address")
        if cfg["PROXY_HOPS"]:
            _bad("AI_PROVIDER", "fake needs PROXY_HOPS=0")
        if values["AI_API_KEY"]:
            _bad("AI_PROVIDER", "fake needs AI_API_KEY to be empty")
    monthly = int(_money(raw, "AI_MONTHLY_BUDGET_INR") // _money(raw, "AI_MAX_COST_INR"))
    if monthly < 1:
        _bad("AI_MONTHLY_BUDGET_INR", "must pay for at least one paste of AI_MAX_COST_INR")
    missing = [] if provider == "fake" else [n for n in AI_REQUIRED if not values[n]]
    if not missing and cfg["WEB_THREADS"] < 4:
        _bad("WEB_THREADS", "must be at least 4 when AI is on")
    return {**off, **values, "AI_ON": not missing, "AI_MISSING": missing, "AI_MONTHLY": monthly,
            "AI_WORKSPACE_DAILY": _int(raw, "AI_WORKSPACE_DAILY", 1, 10000),
            "AI_TIMEOUT_S": _int(raw, "AI_TIMEOUT_S", 5, 50)}


def load(overrides=None, environ=None):
    environ = os.environ if environ is None else environ
    raw = {name: environ.get(name, default) for name, default in DEFAULTS.items()}
    raw.update(INTERNAL)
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

    cfg = dict(raw)
    cfg.update(
        DATA_DIR=os.path.abspath(str(raw["DATA_DIR"])),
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
    )
    cfg.update(_ai(raw, url, cfg))
    return cfg
