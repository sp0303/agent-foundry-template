"""Reading a prescription photo: turning it on, the read itself, the confirm screen and
where it is offered. Off unless the operator set it up and the family's owner turned it on."""
import fcntl
import importlib
import json
import logging
import os
import time
from urllib.parse import urlsplit

from flask import Blueprint, abort, current_app, g, request, url_for

from . import ai, clock, confirm, files
from .ai import photo
from .auth import set_flash
from .forms import form_key, new_form_key, row_id
from .store import RecordsFull
from .text import t
from .web import go, owner_required, page, person_of, saved

bp = Blueprint("slip", __name__)
log = logging.getLogger("smriticare")

# How a read can fail: (offer another try, a read was used).
RESULTS = {"family_limit": (False, False), "month_limit": (False, False), "busy": (True, False),
           "photo": (False, False), "timeout": (True, True), "unavailable": (True, True),
           "refused": (False, True), "bad_answer": (True, True), "unreadable": (False, True)}
SLOTS = 2  # reads at once across all workers, so that other pages keep their threads


# --- is it on? --------------------------------------------------------------

def _own_computer() -> bool:
    """The made-up adapter also needs this of every request: a server where PUBLIC_URL was
    forgotten would otherwise pass the start-up checks."""
    host = urlsplit("//" + request.host).hostname
    return (host in ("localhost", "127.0.0.1", "::1")
            and "X-Forwarded-For" not in request.headers and "Forwarded" not in request.headers)


def available() -> bool:
    config = current_app.config
    return bool(config["AI_NOTICE"]) and (config["AI_PROVIDER"] != "fake" or _own_computer())


def opted_in() -> bool:
    return available() and g.store.opted_in(current_app.config["AI_NOTICE"])


def _qualifies(report) -> bool:
    return report["kind"] == "prescription" and report["mime"] in ("image/jpeg", "image/png")


def can_read(report) -> bool:
    return opted_in() and _qualifies(report)


def link_for(report) -> str | None:
    """The words of the link from a report to its confirm screen, or None for no link."""
    if not can_read(report):
        return None
    read = g.store.slip_read(report["id"])
    return t("slip.check_draft" if read and read["status"] == "unconfirmed" else "slip.read_link")


def offer_for(person_id: int) -> str | None:
    """Where "Have the last prescription? Take a photo" goes. Before the family has opted in
    only the owner sees it, and it opens the notice, never the upload."""
    if not available():
        return None
    if opted_in():
        return url_for("reports.new", person_id=person_id, **{"for": "slip"})
    return url_for("slip.consent", person=person_id) if g.user["role"] == "owner" else None


def family_state() -> str | None:
    """"On" or "Off" for the family page, or None when there is nothing to show."""
    if not available() or g.user["role"] != "owner":
        return None
    return t("ai.on" if opted_in() else "ai.off")


@bp.before_request
def _only_when_available():
    if not available():
        abort(404)


def _report(report_id: int):
    report = g.store.get("reports", report_id)
    if not can_read(report):
        abort(404)
    return report


# --- turning it on and off --------------------------------------------------

def _consent_page(status: int = 200, errors=None):
    notice = current_app.config["AI_NOTICE"]
    person = g.store.find("persons", request.values.get("person", ""))
    on = opted_in()
    return page("ai.html", status, notice=notice, on=on, errors=errors or {}, person=person,
                changed=not on and g.store.ai_consent() is not None,
                daily=current_app.config["AI_FAMILY_DAILY"])


@bp.route("/family/ai", methods=["GET", "POST"])
@owner_required
def consent():
    if request.method == "GET":
        return _consent_page()
    if not request.form.get("agreed"):
        return _consent_page(400, {"agreed": t("ai.error.agree")})
    with g.store.tx():
        g.store.turn_ai_on(current_app.config["AI_NOTICE"], g.user["display_name"])
    person = g.store.find("persons", request.form.get("person", ""))
    if person:
        return saved("flash.ai_on", "reports.new", person_id=person["id"], **{"for": "slip"})
    return saved("flash.ai_on", "slip.consent")


@bp.post("/family/ai/off")
@owner_required
def off():
    with g.store.tx():
        g.store.turn_ai_off(g.user["display_name"])
    return saved("flash.ai_off", "family.index")


# --- reading ----------------------------------------------------------------

def _take_slot():
    """One of the lock files, held until the request ends, or None. Counting running rows
    would not do: opting out removes the row while its request still waits."""
    for number in range(SLOTS):
        handle = open(os.path.join(current_app.config["DATA_DIR"], "locks", f"slip-{number}"), "ab")
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except BlockingIOError:
            handle.close()
    return None


def _read(report) -> str | None:
    """Read one photo into a draft. Returns how it failed, or None."""
    config = current_app.config
    reserved = g.store.reserve_read(report["id"], config["AI_NOTICE"], config["AI_FAMILY_DAILY"],
                                    config["AI_MONTHLY_READS"])
    if reserved[0] != "run":
        return reserved[0] if reserved[0] in RESULTS else None  # else: already there to see
    _, read_id, day, month = reserved
    refund, finished = None, False
    try:
        try:
            jpeg = photo.prepare(files.path_for(config["DATA_DIR"], g.store.family_id, report["stored_name"]))
        except photo.BadPhoto:
            refund = (day, month)  # nothing was sent
            return "photo"
        adapter = importlib.import_module(f"{ai.__name__}.{config['AI_PROVIDER']}")
        draft = ai.check(adapter.read(
            jpeg, instructions=ai.INSTRUCTIONS, schema=ai.SCHEMA, model=config["AI_MODEL"],
            key=config["AI_API_KEY"], deadline=time.monotonic() + config["AI_TIMEOUT_S"]))
        follow_up = report["visit_id"] and (draft["tests"] or any(draft["follow_up"].values()))
        if not draft["readable"] or not (draft["medicines"] or follow_up):
            return "unreadable"
        finished = g.store.finish_read(read_id, json.dumps(draft, ensure_ascii=False))
        return None  # if not finished, it was opted out or deleted meanwhile: thrown away
    except ai.SlipError as error:
        return error.kind
    except Exception as error:  # not its message, which could quote the key or the answer
        log.error(json.dumps({"slip_error": type(error).__name__}))
        return "unavailable"
    finally:
        if not finished:
            g.store.release_read(read_id, refund)


@bp.post("/reports/<int:report_id>/read")
def read(report_id):
    report = _report(report_id)
    started = time.monotonic()
    slot = _take_slot()
    if slot is None:
        result = "busy"
    else:
        with slot:
            result = _read(report)
    log.info(json.dumps({"slip": result or "done", "family": g.store.family_id,
                         "ms": round((time.monotonic() - started) * 1000)}))
    return go("slip.check", report_id=report_id, result=result)


# --- the confirm screen -----------------------------------------------------

def _draft(report) -> tuple:
    row = g.store.slip_read(report["id"])
    if row is None or row["status"] != "unconfirmed":
        return row, None
    return row, json.loads(row["draft"])


def _screen(report, status: int = 200, errors=None, data=None, asked=None):
    """The confirm screen when there is a draft, else the photo and the read button."""
    person = person_of(report)
    visit = g.store.find("visits", report["visit_id"]) if report["visit_id"] else None
    row, draft = _draft(report)
    context = {"report": report, "person": person, "visit": visit, "errors": errors or {},
               "notice": current_app.config["AI_NOTICE"], "timeout": current_app.config["AI_TIMEOUT_S"]}
    if draft is None:
        result = request.args.get("result")
        result = result if result in RESULTS else None
        retry, used = RESULTS.get(result, (True, False))
        return page("slip_read.html", status, running=row is not None, result=result, retry=retry, used=used,
                    daily=current_app.config["AI_FAMILY_DAILY"], **context)
    extras, kind = [], None
    if visit:
        kind = confirm.follow_up_kind(visit, draft["follow_up"]["date"])
        extras = confirm.extra_lines(draft)
    return page("slip.html", status, rows=confirm.view_rows(report, draft, data, asked), draft_id=row["id"],
                follow_up=draft["follow_up"], extras=extras, follow_kind=kind, values=data or {},
                asked=asked or {}, today=clock.today().isoformat(), form_key=new_form_key(),
                doctor=g.store.get("doctors", visit["doctor_id"]) if visit else None,
                doctors=[] if visit else g.store.query(
                    "SELECT id, name FROM doctors WHERE family_id=:fid ORDER BY name COLLATE NOCASE, id"),
                **context)


def _after_save(report):
    """Where a saved slip leads: the wrap-up, else the first steps, else the medicines."""
    if report["visit_id"]:
        return "wrapup.index", {"visit_id": report["visit_id"]}
    step = "start.medicines_step" if g.store.family()["first_brief_at"] is None else "medicines.index"
    return step, {"person_id": report["person_id"]}


@bp.route("/reports/<int:report_id>/slip", methods=["GET", "POST"])
def check(report_id):
    report = _report(report_id)
    if request.method == "GET":
        return _screen(report)
    data = request.form
    try:
        count, repeat, gone = 0, False, False
        with g.store.tx():
            if not g.store.use_form(form_key(data)):
                repeat = True
            else:
                _, draft = _draft(report)
                report = g.store.get("reports", report_id)
                if draft is None or not g.store.take_draft(report_id, row_id(data.get("draft"))):
                    gone = True
                else:
                    count = confirm.save(report, draft, data)
    except confirm.Problems as problems:
        return _screen(report, problems.status, problems.errors, data, problems.asked)
    except RecordsFull:
        return _screen(report, 409, {"form": t("error.records_full")}, data)
    if gone:
        return page("slip_gone.html", 409, person=person_of(report), posted=data)
    endpoint, values = _after_save(report)
    if not repeat:
        set_flash("flash.saved" if not count else
                  f"flash.slip_saved.{'one' if count == 1 else 'other'}|{count}")
    return go(endpoint, **values)


@bp.route("/reports/<int:report_id>/slip/discard", methods=["GET", "POST"])
def discard(report_id):
    report = _report(report_id)
    if request.method == "POST":
        g.store.discard_draft(report_id)
        return go("slip.check", report_id=report_id)
    return page("slip_discard.html", report=report)
