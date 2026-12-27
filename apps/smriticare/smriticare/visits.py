"""Visits: add, edit, the before and after views, the brief and the calendar file."""
from urllib.parse import urlsplit

from flask import Blueprint, Response, abort, current_app, g, request

from . import calendar as ics
from . import clock, medicines, versions
from .brief import (brief_text, build_brief, build_summary, chosen_reports, open_questions, summary_text)
from .doctors import SameName, base_key, find_or_create, known, name_key, prune
from .fmt import day
from .forms import LONG, TELL, Form, clean, form_key, new_form_key, row_id
from .text import t
from .web import go, page, person_of, saved

bp = Blueprint("visits", __name__)


def read_doctor(form: Form) -> tuple:
    """The doctor fields of a form: (a known doctor, None) or (None, a new name)."""
    chosen = clean(form.data.get("doctor"))
    if not chosen or chosen == "new":
        return None, form.name("doctor_name")
    doctor = g.store.find("doctors", chosen)
    if doctor is None:
        if not form.data.get("page"):
            abort(404)
        form.fail("doctor", "visit.error.doctor_gone")  # merged or removed meanwhile
    else:
        typed = form.text("doctor_name")
        if typed and name_key(typed) != base_key(doctor["name_key"]):  # never drop a typed name
            form.fail("doctor_name", "visit.error.two_doctors", doctor=doctor["name"])
    return doctor, None


def read_visit(form: Form, *, latest=None, earliest=None) -> dict:
    """Visit details. The doctor is a known one (an id) or a new name."""
    doctor, doctor_name = read_doctor(form)
    return {
        "doctor_id": doctor["id"] if doctor else None, "doctor_name": doctor_name,
        "specialty": form.text("specialty"), "place": form.text("place"),
        "visit_date": form.day("visit_date", required=True, latest=latest, earliest=earliest),
        "visit_time": form.clock_time("visit_time"),
        "reason": form.long("reason", LONG), "tell_doctor": form.long("tell_doctor", TELL),
    }


def resolve_doctor(store, values: dict, choice: str | None = None) -> dict:
    """Inside a transaction: turn the doctor fields into a doctor_id."""
    values = dict(values)
    name = values.pop("doctor_name")
    if values["doctor_id"] is None:
        values["doctor_id"] = find_or_create(store, name, values["specialty"], values["place"], choice)
    return values


def add_visit(store, person_id: int, values: dict, choice: str | None = None) -> int:
    """Inside a transaction. A blank specialty and place come from the doctor's latest visit."""
    values = resolve_doctor(store, values, choice)
    if not values["specialty"] and not values["place"]:
        last = store.one("SELECT specialty, place FROM visits WHERE family_id=:fid AND doctor_id=:d "
                         "ORDER BY visit_date DESC, id DESC LIMIT 1", {"d": values["doctor_id"]})
        if last:
            values.update(specialty=last["specialty"], place=last["place"])
    return store.insert("visits", person_id=person_id, created_at=clock.now(), **values)


def doctor_of(visit):
    return g.store.get("doctors", visit["doctor_id"])


def list_for(person_id: int) -> list:
    return g.store.query(
        "SELECT v.*, d.name AS doctor FROM visits v JOIN doctors d ON d.id=v.doctor_id AND d.family_id=v.family_id "
        "WHERE v.family_id=:fid AND v.person_id=:p ORDER BY v.visit_date DESC, v.visit_time DESC, v.id DESC",
        {"p": person_id})


@bp.get("/people/<int:person_id>/visits")
def index(person_id):
    person = g.store.get("persons", person_id)
    return page("visits.html", person=person, visits=list_for(person_id), today=clock.today().isoformat())


@bp.route("/people/<int:person_id>/visits/new", methods=["GET", "POST"])
def new(person_id):
    person = g.store.get("persons", person_id)
    values, errors, same, status = {}, {}, None, 400
    if request.method == "POST":
        values = request.form
        form = Form(request.form)
        details = read_visit(form)
        if not form.errors:
            try:
                with g.store.tx():
                    if not g.store.use_form(form_key(request.form)):
                        return go("visits.index", person_id=person_id)
                    visit_id = add_visit(g.store, person_id, details, request.form.get("same_doctor"))
                return saved("flash.visit_saved", "visits.show", visit_id=visit_id)
            except SameName as found:
                same, status, errors = found, 409, {"same_doctor": t("doctor.same_error")}
        else:
            errors = form.errors
    return page("visit_form.html", status if errors else 200, person=person, visit=None, values=values,
                errors=errors, same=same, doctors=known(g.store), form_key=new_form_key())


VISIT_LABELS = {"doctor": "visit.doctor", "visit_date": "visit.date", "visit_time": "visit.time",
                "specialty": "visit.specialty", "place": "visit.place", "reason": "visit.reason",
                "tell_doctor": "visit.tell"}


def visit_shape(visit) -> dict:
    return {**{key: visit[key] or "" for key in VISIT_LABELS if key != "doctor"}, "doctor": str(visit["doctor_id"])}


def _shown(key: str, value: str) -> str:
    if key == "doctor" and (doctor := g.store.find("doctors", value)):
        return doctor["name"]
    return day(value) if key == "visit_date" and value else value


def happened(store, visit) -> bool:
    """Something is recorded as having taken place, so the date cannot be a future one."""
    if visit["status"] == "completed" or visit["doctor_said"] or visit["medicines_reviewed"]:
        return True
    return any(store.one(f"SELECT 1 FROM {table} WHERE family_id=:fid AND {column}=:v LIMIT 1", {"v": visit["id"]})
               for table, column in (("medicine_events", "visit_id"), ("questions", "answered_visit_id"),
                                     ("reports", "visit_id"), ("follow_ups", "visit_id")))


@bp.route("/visits/<int:visit_id>/edit", methods=["GET", "POST"])
def edit(visit_id):
    visit = g.store.get("visits", visit_id)
    values, errors, same, conflict, status = visit_shape(visit), {}, None, None, 400
    base, book_next = versions.snapshot(values), False
    if request.method == "POST":
        values, base = request.form, request.form.get("base", base)
        form = Form(request.form)
        details = read_visit(form)
        if (details["visit_date"] or "") > clock.today().isoformat() and happened(g.store, visit):
            form.fail("visit_date", "visit.error.happened")
            book_next = True
        if not form.errors:
            try:
                with g.store.tx():
                    visit = g.store.get("visits", visit_id)
                    mine = {key: details[key] for key in VISIT_LABELS if key != "doctor"}
                    mine["doctor"] = details["doctor_id"] or details["doctor_name"]
                    conflict = versions.check(g.store, "visits", visit_id, visit_shape(visit), mine,
                                              request.form, VISIT_LABELS, _shown)
                    if conflict is None:
                        choice = request.form.get("same_doctor")
                        g.store.update("visits", visit_id, **resolve_doctor(g.store, details, choice))
                        if details["visit_date"] != visit["visit_date"]:
                            medicines.move_visit(g.store, visit_id, visit["visit_date"], details["visit_date"])
                        versions.touch(g.store, "visits", visit_id)
                        prune(g.store)
                if conflict is None:
                    return saved("flash.saved", "visits.show", visit_id=visit_id)
                values, base, status = conflict["values"], conflict["base"], 409
            except SameName as found:
                same, status, errors = found, 409, {"same_doctor": t("doctor.same_error")}
            except medicines.DateClash as clash:  # the whole save is undone
                conflict, errors = None, clash.errors
        else:
            errors = form.errors
    moves = g.store.one("SELECT 1 FROM medicine_events WHERE family_id=:fid AND visit_id=:v LIMIT 1",
                        {"v": visit_id})
    return page("visit_form.html", status if errors or conflict else 200, person=person_of(visit), visit=visit,
                values=values, errors=errors, same=same, conflict=conflict, base=base, moves=moves, book_next=book_next,
                doctors=known(g.store), form_key=new_form_key())


def _show(visit, status: int = 200, errors=None, conflict=None, ticked=None):
    person, doctor = person_of(visit), doctor_of(visit)
    chosen = chosen_reports(g.store, visit["id"])
    context = {"visit": visit, "person": person, "doctor": doctor, "chosen": chosen, "errors": errors or {},
               "today": clock.today().isoformat()}
    if visit["status"] == "completed":
        summary = build_summary(g.store, visit)
        return page("visit_done.html", status, summary=summary, text=summary_text(summary), **context)
    reports = g.store.query("SELECT * FROM reports WHERE family_id=:fid AND person_id=:p "
                            "ORDER BY report_date DESC, id DESC", {"p": person["id"]})
    now = {r["id"] for r in chosen}
    return page("visit.html", status, questions=open_questions(g.store, person["id"]), reports=reports,
                chosen_ids=now if ticked is None else ticked, conflict=conflict,
                base=conflict["base"] if conflict else versions.snapshot({"reports": ",".join(map(str, sorted(now)))}),
                **context)


@bp.get("/visits/<int:visit_id>")
def show(visit_id):
    return _show(g.store.get("visits", visit_id))


def _ids(value: str) -> set:
    return {row_id(part) for part in value.split(",")} - {0}


@bp.post("/visits/<int:visit_id>/reports")
def choose_reports(visit_id):
    visit = g.store.get("visits", visit_id)
    mine = set()
    for raw in request.form.getlist("report"):
        report = g.store.get("reports", raw)
        if report["person_id"] != visit["person_id"]:
            abort(404)
        mine.add(report["id"])

    def shape(ids):
        return ",".join(str(i) for i in sorted(ids))

    def titles(_key, value):
        return ", ".join(g.store.get("reports", i)["title"] for i in sorted(_ids(value)) if g.store.find("reports", i))

    with g.store.tx():
        current = {r["id"] for r in chosen_reports(g.store, visit_id)}
        conflict = versions.check(g.store, "visit_reports", visit_id, {"reports": shape(current)},
                                  {"reports": shape(mine)}, request.form, {"reports": "nav.reports"}, titles)
        if conflict is None:
            g.store.execute("DELETE FROM visit_reports WHERE family_id=:fid AND visit_id=:v", {"v": visit_id})
            for report_id in mine:
                g.store.insert("visit_reports", visit_id=visit_id, report_id=report_id)
            versions.touch(g.store, "visit_reports", visit_id)
    if conflict:  # keep the ticks this person changed; show the rest as saved
        was = _ids((versions.read_base(request.form) or {}).get("reports", ""))
        edited = mine ^ was
        return _show(visit, 409, conflict=conflict, ticked=(current - edited) | (mine & edited))
    return saved("flash.reports_chosen", "visits.show", visit_id=visit_id)


@bp.post("/visits/<int:visit_id>/delete")
def delete(visit_id):
    visit = g.store.get("visits", visit_id)
    with g.store.tx():
        removed = g.store.execute(
            "DELETE FROM visits WHERE family_id=:fid AND id=:v AND status='planned' "
            "AND NOT EXISTS (SELECT 1 FROM reports WHERE family_id=:fid AND visit_id=:v) "
            "AND NOT EXISTS (SELECT 1 FROM questions WHERE family_id=:fid AND answered_visit_id=:v) "
            "AND NOT EXISTS (SELECT 1 FROM follow_ups WHERE family_id=:fid AND visit_id=:v) "
            "AND NOT EXISTS (SELECT 1 FROM medicine_events WHERE family_id=:fid AND visit_id=:v)",
            {"v": visit_id})
        if removed:
            prune(g.store)
    if not removed:
        return _show(g.store.get("visits", visit_id), 409, {"form": t("visit.error.cannot_delete")})
    return saved("flash.visit_deleted", "visits.index", person_id=visit["person_id"])


@bp.post("/visits/<int:visit_id>/reopen")
def reopen(visit_id):
    visit = g.store.get("visits", visit_id)
    with g.store.tx():
        changed = g.store.execute(
            "UPDATE visits SET status='planned', completed_at=NULL, details_done=0 "
            "WHERE family_id=:fid AND id=:v AND status='completed'", {"v": visit_id})
    if not changed:
        return _show(visit, 409, {"form": t("visit.error.not_completed")})
    return saved("flash.visit_reopened", "visits.show", visit_id=visit_id)


@bp.get("/visits/<int:visit_id>/brief")
def brief(visit_id):
    visit = g.store.get("visits", visit_id)
    if visit["status"] == "completed":
        return go("visits.show", visit_id=visit_id)
    content = build_brief(g.store, visit)
    text = brief_text(content, current_app.config["PUBLIC_URL"] + "/sample")
    g.store.stamp_brief(visit_id)
    return page("brief.html", brief=content, text=text, sample=False, code=None,
                first=request.args.get("first") == "1")


def calendar_response(uid: str, name: str, **event) -> Response:
    host = urlsplit(current_app.config["PUBLIC_URL"]).netloc
    body = ics.build_event(uid=f"{uid}@{host}", zone=clock.zone(), stamp=clock.now(), **event)
    return Response(body, mimetype="text/calendar",
                    headers={"Content-Disposition": f'attachment; filename="{name}.ics"'})


@bp.get("/visits/<int:visit_id>/calendar.ics")
def calendar_file(visit_id):
    visit = g.store.get("visits", visit_id)
    # Only the doctor and place: calendars show on lock screens.
    return calendar_response(f"visit-{visit_id}", "visit",
                             summary=t("calendar.visit", doctor=doctor_of(visit)["name"]),
                             day=visit["visit_date"], time=visit["visit_time"], location=visit["place"])
