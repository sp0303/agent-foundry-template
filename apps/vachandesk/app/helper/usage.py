"""AI token pricing, cost estimation, call logging, daily limits and reports."""
import secrets
from datetime import date

from flask import current_app
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from .. import auth, clock, db

PRICE_SOURCE = "Google's price page as shown by search, 27 Dec 2026"
PRICE_SOURCE_DATE = "2026-12-27"
AUDIO_TOKENS_PER_SECOND = 25
MAX_LIVE_TOKENS = 3_000_000

# US dollars per million tokens (which equals micro-dollars per single token).
PRICES = {
    "gemini-3.1-flash-lite": {
        "source": PRICE_SOURCE,
        "source_date": PRICE_SOURCE_DATE,
        "text_in": 0.25,
        "audio_in": 0.50,
        "text_out": 1.50,
        "audio_out": 1.50,
        "notes": "Thinking tokens count as output.",
    },
    "gemini-3.8-live": {
        "source": PRICE_SOURCE,
        "source_date": PRICE_SOURCE_DATE,
        "text_in": 0.75,
        "audio_in": 3.00,
        "text_out": 4.50,
        "audio_out": 12.00,
    },
    "gemini-3.8-flash-tts": {
        "source": PRICE_SOURCE,
        "source_date": PRICE_SOURCE_DATE,
        "text_in": 0.0,
        "audio_in": 0.0,
        "text_out": 9.00,
        "audio_out": 9.00,
        "changes": [
            {"from": "2027-01-01", "text_out": 18.00, "audio_out": 18.00},
        ],
        "unknown_notes": ["Speech text-in price unknown: counted as 0."],
    },
    "gemini-3.8-flash-lite-tts": {
        "source": PRICE_SOURCE,
        "source_date": PRICE_SOURCE_DATE,
        "text_in": 0.0,
        "audio_in": 0.0,
        "text_out": 6.00,
        "audio_out": 6.00,
        "changes": [
            {"from": "2027-01-01", "text_out": 12.00, "audio_out": 12.00},
        ],
        "unknown_notes": ["Speech text-in price unknown: counted as 0."],
    },
}


def _day_str(day=None):
    if day is None:
        return clock.today().isoformat()
    if isinstance(day, date):
        return day.isoformat()
    return str(day)


def _day_id(email, day):
    return f"{email.strip().lower()}|{day}"


def _norm_model(model):
    if not model:
        return ""
    name = str(model).strip()
    return name[7:] if name.startswith("models/") else name


def _rates(model, day):
    entry = PRICES.get(_norm_model(model))
    if entry is None:
        return None
    rates = {
        "text_in": entry["text_in"],
        "audio_in": entry["audio_in"],
        "text_out": entry["text_out"],
        "audio_out": entry["audio_out"],
    }
    for change in sorted(entry.get("changes") or [], key=lambda c: c["from"]):
        if day >= change["from"]:
            for key in ("text_in", "audio_in", "text_out", "audio_out"):
                if key in change:
                    rates[key] = change[key]
    return rates


def _split_details(details, total):
    text = 0
    audio = 0
    if details:
        for item in details:
            if not isinstance(item, dict):
                continue
            count = int(item.get("tokenCount") or 0)
            modality = str(item.get("modality") or "").upper()
            if modality == "AUDIO":
                audio += count
            else:
                text += count
        remainder = int(total or 0) - (text + audio)
        if remainder > 0:
            text += remainder
    else:
        text = int(total or 0)
    return text, audio


def _split_tokens(usage):
    if not isinstance(usage, dict):
        return 0, 0, 0, 0
    text_in, audio_in = _split_details(
        usage.get("promptTokensDetails"),
        usage.get("promptTokenCount"),
    )
    text_out, audio_out = _split_details(
        usage.get("candidatesTokensDetails"),
        usage.get("candidatesTokenCount"),
    )
    thoughts = int(usage.get("thoughtsTokenCount") or 0)
    text_out += thoughts
    return text_in, audio_in, text_out, audio_out


def cost(model, usage, day=None, seconds=None):
    """Estimate cost in whole micro-dollars. Returns None for unknown models."""
    day_iso = _day_str(day)
    rates = _rates(model, day_iso)
    if rates is None:
        return None
    text_in, audio_in, text_out, audio_out = _split_tokens(usage)
    if (text_in + audio_in + text_out + audio_out) == 0 and seconds:
        audio_out = int(round(float(seconds) * AUDIO_TOKENS_PER_SECOND))
    micro_usd = (
        text_in * rates["text_in"]
        + audio_in * rates["audio_in"]
        + text_out * rates["text_out"]
        + audio_out * rates["audio_out"]
    )
    return int(round(micro_usd))


def record(kind, model, usage, ok, ms, error=None, seconds=None):
    """Record one AI call in `ai_calls`. Never stores content and never raises."""
    try:
        who = auth.who() or {}
        now = clock.now()
        day = _day_str()
        text_in, audio_in, text_out, audio_out = _split_tokens(usage)
        secs = float(seconds) if seconds is not None else 0.0
        if (text_in + audio_in + text_out + audio_out) == 0 and secs > 0:
            audio_out = int(round(secs * AUDIO_TOKENS_PER_SECOND))
        doc = {
            "at": now,
            "day": day,
            "month": day[:7],
            "email": (who.get("email") or "").strip().lower(),
            "owner_id": who.get("owner_id"),
            "kind": kind,
            "model": model,
            "tokens_in": text_in + audio_in,
            "tokens_out": text_out + audio_out,
            "seconds": secs,
            "micro_usd": cost(model, usage, day, seconds=secs if secs > 0 else None),
            "ok": bool(ok),
            "error": str(error)[:200] if error else None,
            "ms": int(ms or 0),
        }
        db.mongo()["ai_calls"].insert_one(doc)
    except Exception:
        return None


def _ensure_day(col, key, email, day):
    try:
        col.update_one(
            {"_id": key},
            {
                "$setOnInsert": {
                    "email": email,
                    "day": day,
                    "chats": 0,
                    "voice_seconds": 0.0,
                    "live_starts": 0,
                }
            },
            upsert=True,
        )
    except DuplicateKeyError:
        pass


def take_chat(email):
    """Consume one chat turn for today if under CHAT_DAILY. Atomic."""
    limit = int(current_app.config.get("CHAT_DAILY", 100))
    if limit <= 0:
        return False
    norm = email.strip().lower()
    day = _day_str()
    key = _day_id(norm, day)
    col = db.mongo()["ai_days"]
    _ensure_day(col, key, norm, day)
    result = col.update_one(
        {"_id": key, "chats": {"$lt": limit}},
        {"$inc": {"chats": 1}},
    )
    return result.matched_count == 1


def voice_left(email):
    """Remaining voice seconds for today."""
    limit = float(current_app.config.get("VOICE_SECONDS_DAILY", 300))
    norm = email.strip().lower()
    key = _day_id(norm, _day_str())
    doc = db.mongo()["ai_days"].find_one({"_id": key}, {"voice_seconds": 1})
    used = float(doc.get("voice_seconds", 0.0)) if doc else 0.0
    return max(0.0, limit - used)


def _clean_int(value):
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return max(0, min(MAX_LIVE_TOKENS, value))
    if isinstance(value, str) and value.isascii() and value.isdigit():
        return min(MAX_LIVE_TOKENS, int(value))
    return 0


def _clean_live_tokens(tokens):
    if not isinstance(tokens, dict):
        return None
    return (
        _clean_int(tokens.get("prompt_text_tokens")),
        _clean_int(tokens.get("prompt_audio_tokens")),
        _clean_int(tokens.get("response_text_tokens")),
        _clean_int(tokens.get("response_audio_tokens")),
    )


def take_voice(email, kind, seconds, owner_id=None, model=None, resuming=False):
    """Reserve voice seconds for speech or live. Returns (grant_id, granted) or None."""
    voice_limit = float(current_app.config.get("VOICE_SECONDS_DAILY", 300))
    if voice_limit <= 0:
        return None
    norm = email.strip().lower()
    day = _day_str()
    key = _day_id(norm, day)
    database = db.mongo()
    col = database["ai_days"]
    _ensure_day(col, key, norm, day)

    if kind == "live":
        requested = min(60.0, max(0.0, float(seconds))) if seconds else 60.0
        if requested <= 0:
            return None
        update_fields = {
            "voice_seconds": {
                "$min": [
                    voice_limit,
                    {"$add": ["$voice_seconds", requested]},
                ]
            }
        }
        if not resuming:
            update_fields["live_starts"] = {"$add": ["$live_starts", 1]}
        before = col.find_one_and_update(
            {"_id": key, "voice_seconds": {"$lt": voice_limit}},
            [{"$set": update_fields}],
            return_document=ReturnDocument.BEFORE,
        )
        if before is None:
            return None
        granted = min(requested, voice_limit - float(before.get("voice_seconds", 0.0)))
    elif kind == "speech":
        requested = max(0.0, float(seconds))
        if requested <= 0:
            return None
        before = col.find_one_and_update(
            {"_id": key, "voice_seconds": {"$lt": voice_limit}},
            [
                {
                    "$set": {
                        "voice_seconds": {
                            "$min": [
                                voice_limit,
                                {"$add": ["$voice_seconds", requested]},
                            ]
                        }
                    }
                }
            ],
            return_document=ReturnDocument.BEFORE,
        )
        if before is None:
            return None
        granted = min(requested, voice_limit - float(before.get("voice_seconds", 0.0)))
    else:
        raise ValueError(f"unknown voice kind: {kind}")

    if granted <= 0:
        return None
    if owner_id is None:
        owner_id = (auth.who() or {}).get("owner_id")
    now = clock.now()
    grant_id = secrets.token_urlsafe(16)
    grant_doc = {
        "_id": grant_id,
        "day_id": key,
        "email": norm,
        "owner_id": owner_id,
        "day": day,
        "kind": kind,
        "granted": granted,
        "started_at": now,
        "settled": False,
        "used": None,
        "refunded": 0.0,
    }
    if kind == "live":
        live_model = model or current_app.config.get("GEMINI_LIVE_MODEL", "gemini-3.8-live")
        grant_doc["model"] = live_model
    database["ai_grants"].insert_one(grant_doc)
    if kind == "live":
        database["ai_calls"].insert_one({
            "at": now,
            "day": day,
            "month": day[:7],
            "email": norm,
            "owner_id": owner_id,
            "kind": "live",
            "model": live_model,
            "tokens_in": 0,
            "tokens_out": 0,
            "seconds": granted,
            "micro_usd": cost(live_model, None, day, seconds=granted),
            "estimated": True,
            "grant_id": grant_id,
            "settled": False,
            "ok": True,
            "error": None,
            "ms": 0,
        })
    return grant_id, granted


def settle_voice(grant_id, used=0.0, owner_id=None, tokens=None, ok=None, error=None, ms=None):
    """Settle a voice grant once only.

    Live grants are charged in full and never refunded unless `ok` is False
    (Google gave no token). Speech grants charge the returned audio length.
    Takes email and owner_id from the grant so settling works after sign-out.
    """
    database = db.mongo()
    grants = database["ai_grants"]
    query = {"_id": grant_id, "settled": False}
    if owner_id is not None:
        query["owner_id"] = owner_id
    grant = grants.find_one_and_update(
        query,
        {"$set": {"settled": True}},
        return_document=ReturnDocument.BEFORE,
    )
    if grant is None:
        return None
    granted = float(grant["granted"])
    now = clock.now()
    if grant["kind"] == "live":
        if ok is False:
            actual_used = 0.0
        else:
            actual_used = granted
    else:
        actual_used = max(0.0, float(used or 0.0))
    refund = max(0.0, granted - actual_used)
    extra = max(0.0, actual_used - granted)
    grants.update_one(
        {"_id": grant_id},
        {"$set": {"used": actual_used, "refunded": refund, "settled_at": now}},
    )
    if refund > 0:
        database["ai_days"].update_one(
            {"_id": grant["day_id"]},
            [
                {
                    "$set": {
                        "voice_seconds": {
                            "$max": [0.0, {"$subtract": ["$voice_seconds", refund]}]
                        }
                    }
                }
            ],
        )
    elif extra > 0:
        database["ai_days"].update_one(
            {"_id": grant["day_id"]},
            {"$inc": {"voice_seconds": extra}},
        )
    if grant["kind"] == "live":
        call_model = grant.get("model") or current_app.config.get("GEMINI_LIVE_MODEL", "gemini-3.8-live")
        day = grant.get("day") or _day_str()
        cleaned = _clean_live_tokens(tokens)
        if ok is False:
            tokens_in = 0
            tokens_out = 0
            final_cost = 0 if cost(call_model, None, day) is not None else None
        else:
            seconds_cost = cost(call_model, None, day, seconds=actual_used)
            if cleaned is not None:
                pt, pa, rt, ra = cleaned
                tokens_in = pt + pa
                tokens_out = rt + ra
                token_usage = {
                    "promptTokenCount": tokens_in,
                    "promptTokensDetails": [
                        {"modality": "TEXT", "tokenCount": pt},
                        {"modality": "AUDIO", "tokenCount": pa},
                    ],
                    "candidatesTokenCount": tokens_out,
                    "candidatesTokensDetails": [
                        {"modality": "TEXT", "tokenCount": rt},
                        {"modality": "AUDIO", "tokenCount": ra},
                    ],
                }
                token_cost = cost(call_model, token_usage, day)
            else:
                tokens_in = 0
                tokens_out = 0
                token_cost = 0
            if seconds_cost is None or token_cost is None:
                final_cost = None
            else:
                final_cost = max(seconds_cost, token_cost)
        call_update = {
            "seconds": actual_used,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "micro_usd": final_cost,
            "estimated": True,
            "settled": True,
            "settled_at": now,
        }
        if ok is not None:
            call_update["ok"] = bool(ok)
        if error is not None:
            call_update["error"] = str(error)[:200]
        if ms is not None:
            call_update["ms"] = int(ms)
        database["ai_calls"].update_one(
            {"grant_id": grant_id, "settled": {"$ne": True}},
            {"$set": call_update},
        )
    return actual_used


def _empty_bucket():
    return {
        "calls": 0,
        "tokens": 0,
        "seconds": 0.0,
        "micro_usd": 0,
        "unknown_cost": 0,
        "failures": 0,
    }


def _add_call(bucket, doc):
    bucket["calls"] += 1
    bucket["tokens"] += int(doc.get("tokens_in") or 0) + int(doc.get("tokens_out") or 0)
    bucket["seconds"] += float(doc.get("seconds") or 0.0)
    micro = doc.get("micro_usd")
    if micro is None:
        bucket["unknown_cost"] += 1
    else:
        bucket["micro_usd"] += int(micro)
    if not doc.get("ok"):
        bucket["failures"] += 1


def report(first_day, last_day):
    """Aggregate AI calls between `first_day` and `last_day` (inclusive YYYY-MM-DD)."""
    first = _day_str(first_day)
    last = _day_str(last_day)
    total = _empty_bucket()
    by_person = {}
    by_model = {}
    by_day = {}
    by_kind = {}
    cursor = db.mongo()["ai_calls"].find({"day": {"$gte": first, "$lte": last}})
    for doc in cursor:
        _add_call(total, doc)
        for mapping, key in (
            (by_person, doc.get("email") or ""),
            (by_model, doc.get("model") or ""),
            (by_day, doc.get("day") or ""),
            (by_kind, doc.get("kind") or ""),
        ):
            bucket = mapping.get(key)
            if bucket is None:
                bucket = _empty_bucket()
                mapping[key] = bucket
            _add_call(bucket, doc)
    return {
        "total": total,
        "by_person": by_person,
        "by_model": by_model,
        "by_day": by_day,
        "by_kind": by_kind,
    }
