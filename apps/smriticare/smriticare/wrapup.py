"""After the visit. Every part is its own form and transaction, so a lost signal costs
one part (architecture.md 5.6)."""
import hashlib
import json
import re

from flask import Blueprint, abort, g, request

from . import clock, files, medicines, questions, versions
from .doctors import SameName
from .brief import build_summary, summary_text
from .fmt import day
from .forms import (LONG, SAID, TELL, Form, FormError, Stale, clean, form_key, new_form_key, row_indexes, row_id)
from .reports import store_upload
from .text import t
from .visits import add_visit, doctor_of
from .web import member_names, page, person_of, saved

bp = Blueprint("wrapup", __name__)

PARTS = ("photo", "said", "medicines", "answers", "follow-ups", "next")


def said_hash(value: str | None) -> str:
    return hashlib.sha256((value or "").encode("utf-8")).hexdigest()


def _complete(store, visit_id: int) -> None:
    """Inside a transaction: saving any part completes the visit."""
    store.execute("UPDATE visits SET status='completed', completed_at=COALESCE(completed_at, :now) "
                  "WHERE family_id=:fid AND id=:v", {"v": visit_id, "now": clock.now()})
    store.stamp("first_wrapup_at")


def _asked(medicine, values, errors) -> dict:
    """Whether a row has to ask about a typed dose, or carries the answer to that question."""
    prefix = f"med-{medicine['id']}-"
    typed = typed_dose(values, prefix, medicine) if values else None
    ask = prefix + "action" in (errors or {})
    return {"ask": ask, "asked": typed if ask or (typed and values.get(prefix + "asked") == typed) else None}


def _show(visit, status: int = 200, errors=None, values=None, open_part=None, said_conflict=None,
          taken=None, same=None):
    visit = g.store.get("visits", visit["id"])
    person, doctor = person_of(visit), doctor_of(visit)
    summary = build_summary(g.store, visit)
    current = g.store.query("SELECT * FROM medicines WHERE family_id=:fid AND person_id=:p AND status='current' "
                            "ORDER BY name COLLATE NOCASE, id", {"p": person["id"]})
    current = [{**dict(m), "seen": medicines.latest_event_id(g.store, m["id"]),
                "base": versions.snapshot(medicines.form_values(m)), **_asked(m, values, errors),
                **{"now_" + k: v for k, v in medicines.form_values(m).items()}} for m in current]
    params = {"p": person["id"]}
    open_questions = g.store.query("SELECT * FROM questions WHERE family_id=:fid AND person_id=:p "
                                   "AND answered_at IS NULL ORDER BY created_at, id", params)
    listed = {m["id"] for m in current}
    lost = [g.store.find("medicines", raw) for raw in shown_rows(values or {})
            if status == 409 and values.get(f"med-{raw}-action") != "same"]
    lost = [m for m in lost if m and m["id"] not in listed]
    return page(
        "wrapup.html", status, lost=lost, visit=visit, person=person, doctor=doctor, summary=summary,
        text=summary_text(summary), errors=errors or {}, values=values or {},
        open_part=open_part or request.args.get("open"), current=current,
        questions=open_questions, taken=taken or [], same=same,
        said_by=versions.editor(g.store, "visits", visit["id"]) if said_conflict is not None else None,
        said_seen=said_hash(visit["doctor_said"]), said_conflict=said_conflict,
        future=visit["visit_date"] > clock.today().isoformat(), members=member_names(),
        form_key=new_form_key(), next_saved=request.args.get("saved") == "next",
        slip_saved=g.store.one("SELECT 1 FROM medicine_events WHERE family_id=:fid AND visit_id=:v "
                               "AND source='photo' LIMIT 1", {"v": visit["id"]}))


@bp.get("/visits/<int:visit_id>/wrap-up")
def index(visit_id):
    return _show(g.store.get("visits", visit_id))


def _done(visit_id: int, message: str = "flash.saved", **values):
    return saved(message, "wrapup.index", visit_id=visit_id, **values)


def _who_changed(stale: Stale) -> str:
    if stale.medicine_id is None:
        return t("wrap.error.stale")
    medicine = g.store.get("medicines", stale.medicine_id)
    return t("medicine.error.stale_named", name=medicines.last_editor(g.store, medicine["id"]),
             medicine=medicine["name"])


def _refreshed(visit, data) -> dict:
    """A medicine changed meanwhile: keep what this person edited in each row and show the
    present values in the rest, so saving again writes only their own edits."""
    values = data.to_dict()
    for medicine in g.store.query("SELECT * FROM medicines WHERE family_id=:fid AND person_id=:p "
                                  "AND status='current'", {"p": visit["person_id"]}):
        prefix = f"med-{medicine['id']}-"
        if prefix + "seen" not in data:
            continue
        current = {key: str(value) for key, value in medicines.form_values(medicine).items()}
        typed = medicines.tidy_units({n: data[prefix + n] for n in DOSE_FIELDS if prefix + n in data})
        base = versions.read_base({"base": data.get(prefix + "base")}) or {}
        merged = versions.merge(base, current, typed, together=[medicines.PATTERN_FIELDS])
        values.update({prefix + n: merged[n] for n in DOSE_FIELDS if n in merged})
        values[prefix + "base"] = versions.snapshot(current)
    return values


def _part(part: str):
    """Shared handling: the visit's date, stale forms and refilling after errors."""
    def decorate(handler):
        def view(visit_id):
            visit = g.store.get("visits", visit_id)
            if visit["visit_date"] > clock.today().isoformat():
                return _show(visit, 400, {"form": t("wrap.error.future", date=day(visit["visit_date"]))})
            try:
                return handler(visit)
            except FormError as error:
                status = 409 if any(name.endswith("-dup") for name in error.errors) else 400
                return _show(visit, status, error.errors, request.form, part)
            except Stale as stale:
                return _show(visit, 409, {"form": _who_changed(stale)}, _refreshed(visit, request.form), part)
            except SameName as found:
                return _show(visit, 409, {"same_doctor": t("doctor.same_error")}, request.form, part, same=found)
            except files.UploadError as error:
                return _show(visit, error.status, {"file": t(error.key)}, request.form, part)
        view.__name__ = f"part_{part.replace('-', '_')}"
        bp.add_url_rule(f"/visits/<int:visit_id>/wrap-up/{part}", view.__name__, view, methods=["POST"])
        return view
    return decorate


def _nothing():
    raise FormError({"form": t("wrap.error.nothing")})


@_part("photo")
def photo(visit):
    given = [u for u in (request.files.get("photo"), request.files.get("file")) if u and u.filename]
    for upload in given:  # a bad one stops both, before anything is kept
        files.check(upload)
    title = t("wrap.photo_title", doctor=doctor_of(visit)["name"], date=day(visit["visit_date"]))
    key = form_key(request.form)
    for number, upload in enumerate(given or [None]):
        store_upload(g.store, upload, person_id=visit["person_id"], title=title[:120],
                     report_date=visit["visit_date"], kind="prescription", by=g.user["display_name"],
                     key=key if number == 0 else f"{key}+{number}", visit_id=visit["id"],
                     after=lambda: _complete(g.store, visit["id"]))
    return _done(visit["id"], "flash.photo_saved")


@_part("said")
def said(visit):
    form = Form(request.form)
    text = form.long("said", SAID)
    form.check()
    if text is None:
        _nothing()
    conflict, shown = None, request.form
    with g.store.tx():
        stored = g.store.get("visits", visit["id"])["doctor_said"]
        if stored != text and said_hash(stored) != request.form.get("seen"):
            conflict = stored or ""
        else:
            g.store.update("visits", visit["id"], doctor_said=text)
            versions.touch(g.store, "visits", visit["id"])
            _complete(g.store, visit["id"])
    if conflict is not None:
        if said_hash(text) == request.form.get("seen"):  # not edited here: show what is saved
            shown = {"said": conflict}
        return _show(visit, 409, {"said": t("wrap.error.said_changed")}, shown, "said", conflict)
    return _done(visit["id"])


DOSE_FIELDS = ("strength", *medicines.SLOTS, "other", "units")


def typed_dose(data, prefix: str, medicine) -> str | None:
    """A fingerprint of what was typed into a row's dose boxes, or None when they still say
    what the medicine says, or what the form showed when it was opened."""
    current = medicines.form_values(medicine)
    typed = {n: (clean(data.get(prefix + n)) or "") if prefix + n in data else str(current[n])
             for n in DOSE_FIELDS}
    base = versions.read_base({"base": data.get(prefix + "base")})
    if any(all(typed[n] == str(shown.get(n, "")) for n in DOSE_FIELDS) for shown in (current, base or current)):
        return None
    form = Form({prefix + n: value for n, value in typed.items()})
    dose = medicines.read_dose(form, prefix)
    if not form.errors and all(dose[key] == medicine[key] for key in dose):
        return None
    return said_hash(json.dumps(typed, sort_keys=True))


def shown_rows(form) -> list:
    """The medicines the page showed. Found by the hidden `seen` field, because a browser sends
    nothing at all for radios nobody selected."""
    return sorted({found[1] for name in form if (found := re.fullmatch(r"med-(.*)-(seen|action)", name))})


def _read_medicine_rows(visit):
    """Parse the whole medicines part before anything is written."""
    form = Form(request.form)
    changes, additions = [], []
    for raw in shown_rows(request.form):
        medicine = g.store.get("medicines", raw)
        if medicine["person_id"] != visit["person_id"]:
            abort(404)
        prefix = f"med-{medicine['id']}-"
        action = request.form.get(prefix + "action")
        if action not in ("same", "changed", "stopped"):
            action = None
        typed = typed_dose(request.form, prefix, medicine)
        if typed and action != "changed" and (action is None or request.form.get(prefix + "asked") != typed):
            # never drop a typed dose: ask, and accept "Same" or "Stopped" only as the answer
            form.errors[prefix + "action"] = t("wrap.error.typed_dose", name=medicine["name"])
            continue
        if action is None:  # every row shown needs an answer, or nothing is saved
            form.fail(prefix + "action", "wrap.error.unanswered", medicine=medicine["name"])
        if action in (None, "same"):
            continue
        seen = request.form.get(prefix + "seen", "")
        row = {"id": medicine["id"], "action": action, "prefix": prefix,
               "seen": row_id(seen),
               "when": form.day(prefix + "date", latest=clock.today()) or visit["visit_date"],
               "reason": form.text(prefix + "reason", LONG)}
        if action == "changed":
            row["values"] = medicines.read_dose(form, prefix)
        changes.append(row)
    doctor = doctor_of(visit)["name"]
    for index in row_indexes(request.form, "new"):
        prefix = f"new-{index}-"
        names = ("name", "strength", "morning", "afternoon", "night", "other", "units", "purpose")
        if not any(clean(request.form.get(prefix + name)) for name in names):
            continue
        values = medicines.read_medicine(form, prefix)
        values["prescriber"] = values["prescriber"] or doctor
        values["start_date"] = visit["visit_date"]
        additions.append((prefix, values))
    return form, changes, additions


@_part("medicines")
def medicines_part(visit):
    form, changes, additions = _read_medicine_rows(visit)
    answer = form.choice("changed_any", ("yes", "no"), required=True)
    if answer == "no" and (changes or additions):
        form.fail("changed_any", "wrap.error.no_but_changes")
    if answer == "yes" and not changes and not additions and not form.errors:
        form.fail("changed_any", "wrap.error.yes_but_nothing")
    form.check()
    by = g.user["display_name"]
    with g.store.tx():
        if g.store.use_form(form_key(request.form)):
            for row in changes:
                common = {"seen": row["seen"], "by": by, "reason": row["reason"], "visit_id": visit["id"],
                          "field": row["prefix"] + "date"}
                if row["action"] == "changed":
                    medicines.change(g.store, row["id"], row["values"], row["when"],
                                     same_field=row["prefix"] + "strength", **common)
                else:
                    medicines.stop(g.store, row["id"], row["when"], **common)
            medicines.check_duplicates(g.store, visit["person_id"], [
                (prefix, values["name"], request.form.get(prefix + "dup")) for prefix, values in additions])
            for _, values in additions:
                medicines.add(g.store, visit["person_id"], {**values, "stock_milli": None, "stock_date": None},
                              by=by, visit_id=visit["id"])
            g.store.update("visits", visit["id"], medicines_reviewed=1)
            _complete(g.store, visit["id"])
    return _done(visit["id"])


@_part("answers")
def answers(visit):
    form = Form(request.form)
    filled = []
    for name in request.form:
        if not name.startswith("answer-"):
            continue
        question = g.store.get("questions", name[7:])
        if question["person_id"] != visit["person_id"]:
            abort(404)
        answer = form.long(name, TELL)
        if answer:
            filled.append((question["id"], answer))
    form.check()
    if not filled:
        if any(name.startswith("replace-") for name in request.form):  # emptied: theirs stays
            return _done(visit["id"], "flash.answer_kept")
        _nothing()
    with g.store.tx():
        taken, save = [], []
        for question_id, answer in filled:
            question = g.store.get("questions", question_id)
            if question["answered_at"] is not None:
                if question["answer"] == answer:
                    continue
                if request.form.get(f"replace-{question_id}") != said_hash(question["answer"]):
                    taken.append({**dict(question), "seen": said_hash(question["answer"]), "typed": answer,
                                  "by": versions.editor(g.store, "questions", question_id)})
                    continue
            save.append((question_id, answer))
        if not taken:
            for question_id, answer in save:
                g.store.update("questions", question_id, answer=answer, answered_visit_id=visit["id"],
                               answered_at=clock.now())
                versions.touch(g.store, "questions", question_id)
            _complete(g.store, visit["id"])
    if taken:  # nothing at all is saved until each is decided
        return _show(visit, 409, {"form": t("wrap.error.answer_taken")}, request.form, "answers", taken=taken)
    return _done(visit["id"])


@_part("follow-ups")
def follow_ups(visit):
    form = Form(request.form)
    rows = []
    for index in row_indexes(request.form, "fu"):
        prefix = f"fu-{index}-"
        if not clean(request.form.get(prefix + "task")) and not clean(request.form.get(prefix + "due")):
            continue
        rows.append({"task": form.text(prefix + "task", LONG, required=True),
                     "owner_name": form.text(prefix + "who") or g.user["display_name"],
                     "due_date": form.day(prefix + "due", required=True)})
    form.check()
    if not rows:
        _nothing()
    with g.store.tx():
        if g.store.use_form(form_key(request.form)):
            for row in rows:
                g.store.insert("follow_ups", person_id=visit["person_id"], visit_id=visit["id"],
                               created_at=clock.now(), **row)
            _complete(g.store, visit["id"])
    return _done(visit["id"])


@_part("next")
def next_visit(visit):
    form = Form(request.form)
    when = form.day("next_date", earliest=clock.parse_day(visit["visit_date"]))
    at = form.clock_time("next_time")
    question = form.long("next_question", LONG)
    name = form.text("next_doctor")
    if at and not when and "next_date" not in form.errors:
        form.fail("next_date", "wrap.error.time_without_date")
    form.check()
    if not when and not question:
        _nothing()
    with g.store.tx():
        if g.store.use_form(form_key(request.form)):
            if when:
                current = doctor_of(visit)
                same = not name or name == current["name"]
                add_visit(g.store, visit["person_id"], {
                    "doctor_id": current["id"] if same else None, "doctor_name": None if same else name,
                    "specialty": visit["specialty"] if same else None, "place": visit["place"] if same else None,
                    "visit_date": when, "visit_time": at, "reason": None, "tell_doctor": None},
                    request.form.get("same_doctor"))
            if question:
                questions.add(g.store, visit["person_id"], question, g.user["display_name"])
    return _done(visit["id"], "flash.next_saved", saved="next")


@bp.post("/visits/<int:visit_id>/wrap-up/finish")
def finish(visit_id):
    visit = g.store.get("visits", visit_id)
    if visit["visit_date"] > clock.today().isoformat():
        return _show(visit, 400, {"form": t("wrap.error.future", date=day(visit["visit_date"]))})
    with g.store.tx():
        changed = g.store.execute("UPDATE visits SET details_done=1 WHERE family_id=:fid AND id=:v "
                                  "AND status='completed'", {"v": visit_id})
    if not changed:
        return _show(visit, 400, {"form": t("wrap.error.nothing")})
    return saved("flash.wrap_finished", "home.home")


