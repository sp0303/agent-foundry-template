"""Settings from the environment, checked at start-up. An invalid value stops the
app with one line saying why."""
import ipaddress
import json
import os
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .ai import PROVIDERS
from .text import APP_NAME

# Of the notice wording. Change it with the wording: every family is then asked again.
NOTICE_VERSION = "1"
FAKE_FACT = "Test mode, nobody"
NOTICE_FACTS = ("AI_COMPANY", "AI_COUNTRY", "AI_RETENTION")

DEFAULTS = {
    "DATA_DIR": "./data",
    "MONGO_URL": "mongodb://127.0.0.1:27017",
    "MONGO_DB": APP_NAME.lower(),
    "PUBLIC_URL": "http://localhost:8000",
    "PROXY_HOPS": "0",
    "BIND": "127.0.0.1:8000",
    "WEB_WORKERS": "2",
    "WEB_THREADS": "4",
    "APP_TZ": "Asia/Kolkata",
    "OPEN_SIGNUP": "1",
    "SIGNUP_CODES": "",
    "PLANS_JSON": '{"free":{"people":5,"storage_mb":300}}',
    "OPERATOR_NAME": "",
    "OPERATOR_CONTACT": "",
    "OPERATOR_COUNTRY": "",
    "MIN_FREE_MB": "500",
    "BACKUP_DAYS": "7",
    "MAX_RECORDS": "2000",
    "AI_PROVIDER": "",
    "AI_MODEL": "",
    "AI_API_KEY": "",
    "AI_COMPANY": "",
    "AI_COUNTRY": "",
    "AI_RETENTION": "",
    "AI_FAMILY_DAILY": "5",
    "AI_MONTHLY_BUDGET_INR": "500",
    "AI_MAX_COST_INR": "5",
    "AI_TIMEOUT_S": "40",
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
    def __init__(self, reason: str):
        super().__init__(f"smriticare: {reason}")


def _number(name: str, value: str, low: int, high: int) -> int:
    if not re.fullmatch(r"[0-9]{1,9}", value) or not low <= int(value) <= high:
        raise ConfigError(f"{name} must be a whole number from {low} to {high}")
    return int(value)


def _public_url(value: str) -> str:
    parts = urlsplit(value)
    if (parts.scheme not in ("http", "https") or not parts.netloc or parts.query
            or parts.fragment or not re.fullmatch(r"(/[A-Za-z0-9._~-]+)*/?", parts.path)):
        raise ConfigError("PUBLIC_URL must be a full http(s) address, such as https://example.in/smriticare")
    return value.rstrip("/")


def _signup_codes(value: str) -> dict:
    codes = {}
    for item in filter(None, (part.strip() for part in value.split(","))):
        code, sep, channel = item.partition(":")
        code = code.strip().upper()
        channel = channel.strip()
        if (not sep or not re.fullmatch(r"[A-Z0-9-]{4,40}", code)
                or not re.fullmatch(r"[a-z0-9-]{1,30}", channel) or channel == "none"):
            raise ConfigError("SIGNUP_CODES must look like CODE:channel,CODE:channel ('none' is reserved)")
        codes[code] = channel
    return codes


def _plans(value: str) -> dict:
    try:
        plans = json.loads(value)
        assert isinstance(plans, dict) and "free" in plans
        for plan in plans.values():
            for key in ("people", "storage_mb"):
                assert type(plan[key]) is int and plan[key] >= 0
    except (ValueError, AssertionError, KeyError, TypeError):
        raise ConfigError("PLANS_JSON must map plan names to whole numbers 'people' and "
                          "'storage_mb', and contain 'free'") from None
    return plans


def _admin_emails(value: str) -> frozenset[str]:
    return frozenset(part.strip().lower() for part in value.split(",") if part.strip())


def _loopback(host: str) -> bool:
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _ai(config: dict) -> dict:
    """The photo-reading settings. AI_NOTICE is None while the feature is off."""
    for name in ("AI_PROVIDER", "AI_MODEL", "AI_API_KEY"):
        config[name] = config[name].strip()
    provider = config["AI_PROVIDER"]
    values = {
        "AI_FAMILY_DAILY": _number("AI_FAMILY_DAILY", config["AI_FAMILY_DAILY"], 0, 10**6),
        "AI_TIMEOUT_S": _number("AI_TIMEOUT_S", config["AI_TIMEOUT_S"], 5, 50),
        "AI_NOTICE": None, "AI_MONTHLY_READS": 0,
    }
    budget = _number("AI_MONTHLY_BUDGET_INR", config["AI_MONTHLY_BUDGET_INR"], 0, 10**8)
    cost = _number("AI_MAX_COST_INR", config["AI_MAX_COST_INR"], 1, 10**6)
    model_and_key = (config["AI_MODEL"], config["AI_API_KEY"])
    if not provider and not any(model_and_key):
        return values
    facts = [config[name].strip() for name in NOTICE_FACTS]
    if provider == "fake":
        url = urlsplit(config["PUBLIC_URL"])
        bind = config["BIND"].rsplit(":", 1)[0].strip("[]")
        if not (url.scheme == "http" and _loopback(url.hostname or "") and _loopback(bind)
                and config["PROXY_HOPS"] == 0 and not any(model_and_key) and not any(facts)):
            raise ConfigError("AI_PROVIDER=fake is only for your own computer: PUBLIC_URL http on localhost, "
                              "a loopback BIND, PROXY_HOPS=0 and no other AI_MODEL, AI_API_KEY or notice settings")
        facts = [FAKE_FACT] * 3
    elif provider not in PROVIDERS or not all(model_and_key):
        raise ConfigError("set all of AI_PROVIDER, AI_MODEL and AI_API_KEY, or none; AI_PROVIDER must be "
                          "one of: " + ", ".join(PROVIDERS))
    if config["WEB_THREADS"] < 4:
        raise ConfigError("WEB_THREADS must be at least 4 while AI is on")
    values["AI_MONTHLY_READS"] = budget // cost
    if values["AI_MONTHLY_READS"] < 1:
        raise ConfigError("AI_MONTHLY_BUDGET_INR must cover at least one read at AI_MAX_COST_INR")
    if all(facts):
        values["AI_NOTICE"] = {"company": facts[0], "country": facts[1], "retention": facts[2],
                               "version": NOTICE_VERSION}
    return values


def load(overrides: dict | None = None) -> dict:
    raw = {name: os.environ.get(name, default) for name, default in DEFAULTS.items()}
    overrides = dict(overrides or {})
    for name in DEFAULTS:
        if name in overrides:
            raw[name] = str(overrides.pop(name))
    if raw["OPEN_SIGNUP"] not in ("0", "1"):
        raise ConfigError("OPEN_SIGNUP must be 0 or 1")
    try:
        ZoneInfo(raw["APP_TZ"])
    except Exception:
        raise ConfigError("APP_TZ is not a known time zone") from None
    config = dict(raw)
    config.update(
        DATA_DIR=os.path.abspath(raw["DATA_DIR"]),
        PUBLIC_URL=_public_url(raw["PUBLIC_URL"]),
        PROXY_HOPS=_number("PROXY_HOPS", raw["PROXY_HOPS"], 0, 10),
        WEB_WORKERS=_number("WEB_WORKERS", raw["WEB_WORKERS"], 1, 64),
        WEB_THREADS=_number("WEB_THREADS", raw["WEB_THREADS"], 1, 64),
        OPEN_SIGNUP=raw["OPEN_SIGNUP"] == "1",
        SIGNUP_CODES=_signup_codes(raw["SIGNUP_CODES"]),
        PLANS=_plans(raw["PLANS_JSON"]),
        MIN_FREE_MB=_number("MIN_FREE_MB", raw["MIN_FREE_MB"], 0, 10**8),
        BACKUP_DAYS=_number("BACKUP_DAYS", raw["BACKUP_DAYS"], 1, 3650),
        MAX_RECORDS=_number("MAX_RECORDS", raw["MAX_RECORDS"], 1, 1_000_000),
        GOOGLE_CLIENT_ID=raw["GOOGLE_CLIENT_ID"].strip(),
        ADMIN_EMAILS=_admin_emails(raw["ADMIN_EMAILS"]),
        GEMINI_API_KEY=raw["GEMINI_API_KEY"].strip(),
        GEMINI_TEXT_MODEL=raw["GEMINI_TEXT_MODEL"].strip(),
        GEMINI_SPEECH_MODEL=raw["GEMINI_SPEECH_MODEL"].strip(),
        GEMINI_LIVE_MODEL=raw["GEMINI_LIVE_MODEL"].strip(),
        CHAT_DAILY=_number("CHAT_DAILY", raw["CHAT_DAILY"], 0, 10**6),
        VOICE_SECONDS_DAILY=_number("VOICE_SECONDS_DAILY", raw["VOICE_SECONDS_DAILY"], 0, 10**6),
        LIVE_STARTS_DAILY=_number("LIVE_STARTS_DAILY", raw["LIVE_STARTS_DAILY"], 0, 10**6),
    )
    config.update(_ai(config))
    config.update(overrides)
    return config
