"""One paste: consent, reserve, call, check, save. AI never sets a price and never sends.

The routes are in pastes.py. Everything an AI answer touches goes through here."""
import contextlib
import hashlib
import ipaddress
import json
import logging
import time
import traceback
from datetime import timedelta
from urllib.parse import urlsplit

from flask import abort, current_app, request

from . import ai, clock, items, settings
from .ai import checks
from .config import is_loopback
from .db import tx
from .text import t

PASTE_MAX = 3000
ROOM = 5              # extras a plan must have room for before a paste
RUNNING = 90          # a "running" paste older than this has failed
TEXT_KEPT = 7 * 86400
NOTICE = ("ai.notice.1", "ai.notice.2", "ai.notice.3", "ai.notice.4", "ai.notice.5",
          "ai.notice.6", "ai.notice.7")
# In trying-out mode no company gets anything, so nothing is said about one.
TRIAL_NOTICE = ("ai.notice.fake", "ai.notice.2", "ai.notice.3", "ai.notice.5", "ai.notice.7")

log = logging.getLogger("app.requests")


# ---- is it on? ---------------------------------------------------------------

def available():
    """AI is set up. The fake provider also answers only to this computer itself."""
    cfg = current_app.config
    if not cfg["AI_ON"]:
        return False
    if cfg["AI_PROVIDER"] != "fake":
        return True
    try:
        caller = ipaddress.ip_address(request.remote_addr or "").is_loopback
        return caller and is_loopback(urlsplit("//" + request.host).hostname)
    except ValueError:
        return False


def trying_out():
    return current_app.config["AI_PROVIDER"] == "fake"


def notice():
    """[(text key, values)] of the points a person agrees to."""
    cfg = current_app.config
    facts = {"company": cfg["AI_COMPANY"], "country": cfg["AI_COUNTRY"],
             "retention": cfg["AI_RETENTION"], "backup_days": cfg["BACKUP_DAYS"],
             "daily": cfg["AI_WORKSPACE_DAILY"]}
    keys = TRIAL_NOTICE if trying_out() else NOTICE
    return [(key, facts) for key in keys]


def version():
    """Changes with the wording or with who gets the text, where, and for how long."""
    cfg = current_app.config
    facts = [] if trying_out() else [cfg["AI_COMPANY"], cfg["AI_COUNTRY"], cfg["AI_RETENTION"]]
    wording = [t(key, **{name: "{" + name + "}" for name in values}) for key, values in notice()]
    return hashlib.sha256(json.dumps([wording, facts]).encode("utf-8")).hexdigest()


def consent(store):
    """The consent in force, whatever it was given for, or None."""
    return store.one("SELECT * FROM ai_consents WHERE workspace_id=:wid AND withdrawn_at IS NULL")


def opted_in(store):
    row = consent(store)
    return bool(row) and row["version"] == version()


def ready(store):
    """Whether to offer drafting on a page."""
    return available() and opted_in(store)


def turn_on(store, shown):
    """False when the notice changed since it was shown."""
    with tx():
        if shown != version():
            return False
        if not opted_in(store):
            _withdraw(store)
            company = "" if trying_out() else current_app.config["AI_COMPANY"]
            store.insert("ai_consents", {"company": company, "version": shown,
                                         "given_at": clock.now()})
        return True


def _withdraw(store):
    row = consent(store)
    if row:
        store.update("ai_consents", row["id"], {"withdrawn_at": clock.now()})


def turn_off(store):
    """Pasted text goes; drafts, their labels and messages stay."""
    with tx():
        _withdraw(store)
        store.delete_pastes()
    store.checkpoint()


def delete_text(store, paste_id):
    with tx():
        store.update("ai_pastes", paste_id, {"text": None})
    store.checkpoint()


# ---- reading -----------------------------------------------------------------

def paste(store, paste_id):
    """A paste as it stands now: text past seven days is not read, and a call that never came
    back has failed."""
    row = store.get("ai_pastes", paste_id)
    now = clock.now()
    if row["started_at"] <= now - TEXT_KEPT:
        row["text"] = None
    if row["status"] == "running" and row["started_at"] <= now - RUNNING:
        row["status"], row["problem"] = "failed", "unavailable"
    return row


def drafts(store, paste_id):
    return store.query(
        "SELECT i.*, d.verdict, d.scope_line, d.scope_list, d.message, d.amount_removed, d.made_up, "
        "d.checked_at FROM ai_drafts d JOIN items_now i ON i.id=d.item_id "
        "WHERE d.workspace_id=:wid AND d.paste_id=:paste ORDER BY i.id", {"paste": paste_id})


def marks(store):
    """{item id: the label its row in a list carries}: made up, or not yet checked."""
    found = store.query("SELECT item_id, made_up FROM ai_drafts WHERE workspace_id=:wid "
                        "AND (made_up=1 OR checked_at IS NULL)")
    return {r["item_id"]: "ai.made_up" if r["made_up"] else "ai.unchecked" for r in found}


# ---- one paste ---------------------------------------------------------------

def start(store, project_id, text, form_key):
    """Reserve: (paste id, None) for a paste to run, (paste id, "seen") for a form sent before,
    or (None, which limit is full)."""
    cfg = current_app.config
    with tx():
        if not opted_in(store):
            abort(404)
        seen = store.one("SELECT id FROM ai_pastes WHERE workspace_id=:wid AND form_key=:key",
                         {"key": form_key})
        if seen:
            return seen["id"], "seen"
        store.get("projects", project_id)
        if items.count_extras(store) + ROOM > settings.limits(store)["extras"]:
            return None, "room"
        now = clock.now()
        today = clock.today()
        return store.reserve_paste(
            {"project_id": project_id, "form_key": form_key, "text": text, "status": "running",
             "started_at": now},
            day=today.isoformat(), month=today.strftime("%Y-%m"),
            daily=cfg["AI_WORKSPACE_DAILY"], monthly=cfg["AI_MONTHLY"], running_since=now - RUNNING)


def _data(text, project):
    """All that is sent with the instructions: the message and the two scope lists."""
    return json.dumps({"their_message": text,
                       "included": checks.scope_lines(project["included"]),
                       "not_included": checks.scope_lines(project["not_included"])},
                      ensure_ascii=False)


def run(store, paste_id, project_id, text):
    """Call, check and save a reserved paste, with no transaction open during the call. Every
    failure marks the paste; none of them reaches the person as an error page."""
    cfg = current_app.config
    started = time.monotonic()
    try:
        data = _data(text, store.get("projects", project_id))
        raw = ai.provider(cfg["AI_PROVIDER"])(
            ai.INSTRUCTIONS, data, ai.SCHEMA, ai.MAX_TOKENS, started + cfg["AI_TIMEOUT_S"], cfg)
        outcome = _save(store, paste_id, project_id, *checks.parse(raw))
    except ai.AiError as error:
        outcome = error.kind
        _fail(store, paste_id, outcome)
    except Exception as error:  # type and places only: a message could hold their text
        frames = traceback.extract_tb(error.__traceback__)
        log.error(json.dumps({"event": "error", "type": type(error).__name__,
                              "stack": [f"{f.filename}:{f.lineno} {f.name}" for f in frames]}))
        outcome = "unavailable"
        _fail(store, paste_id, outcome)
    log.info(json.dumps({"event": "ai", "workspace": store.workspace_id, "outcome": outcome,
                         "ms": round((time.monotonic() - started) * 1000)}))


def _fail(store, paste_id, problem):
    # After an opt-out or a deleted workspace there is no row left to mark.
    with contextlib.suppress(Exception), tx():
        store.update("ai_pastes", paste_id, {"status": "failed", "problem": problem},
                     "AND status='running'")


def _save(store, paste_id, project_id, found, more):
    """Returns the outcome: ready, none, plan or dropped."""
    fake = trying_out()
    with tx():
        now = clock.now()
        row = store.find("ai_pastes", paste_id)
        # Opted out, the workspace deleted, or too late: the answer is thrown away.
        if not row or row["status"] != "running" or row["started_at"] <= now - RUNNING \
                or not opted_in(store):
            return "dropped"
        problem = None
        if not found:
            problem = "none"
        elif items.count_extras(store) + len(found) > settings.limits(store)["extras"]:
            problem = "plan"
        if problem:
            store.update("ai_pastes", paste_id, {"status": "failed", "problem": problem})
            return problem
        store.update("ai_pastes", paste_id, {"status": "ready", "more": int(more)})
        project = store.get("projects", project_id)
        valid_until = (clock.today() + timedelta(days=7)).isoformat()
        for request_ in found:
            draft = checks.clean_request(request_, t("ai.title_removed"))
            verdict, line, name = checks.match_scope(
                draft["verdict"], draft["quote"], project["included"], project["not_included"])
            item_id = items.create_draft(store, project, {
                "title": draft["title"], "details": draft["details"], "price_paise": None,
                "extra_days": 0, "valid_until": valid_until})
            store.insert("ai_drafts", {
                "item_id": item_id, "paste_id": paste_id, "verdict": verdict, "scope_line": line,
                "scope_list": name, "message": draft["message"],
                "amount_removed": draft["amount_removed"], "made_up": int(fake)})
        return "ready"

