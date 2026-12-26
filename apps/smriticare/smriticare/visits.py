"""Visits: add, edit, the before and after views, the brief and the calendar file."""
from urllib.parse import urlsplit

from flask import Blueprint, Response, abort, current_app, g, request

from . import calendar as ics
from . import clock
from .brief import (brief_text, build_brief, build_summary, chosen_reports, open_questions, summary_text)
from .doctors import find_or_create, known, prune
from .forms import LONG, TELL, Form, clean, form_key, new_form_key
from .text import t
from .web import go, page, person_of, saved

bp = Blueprint("visits", __name__)


def read_visit(form: Form, *, latest=None, earliest=None) -> dict:
    """Visit details. The doctor is a known one (an id) or a new name."""
    chosen = clean(form.data.get("doctor"))
    doctor_id = doctor_name = None
    if chosen and chosen != "new":
        doctor_id = g.store.get("doctors", chosen)["id"]
    else:
        doctor_name = form.text("doctor_name", required=True)
    return {
        "doctor_id": doctor_id, "doctor_name": doctor_name,
        "specialty": form.text("specialty"), "place": form.text("place"),
        "visit_date": form.day("visit_date", required=True, latest=latest, earliest=earliest),
        "visit_time": form.clock_time("visit_time"),
        "reason": form.long("reason", LONG), "tell_doctor": form.long("tell_doctor", TELL),
    }


def resolve_doctor(store, values: dict) -> dict:
    """Inside a transaction: turn the doctor fields into a doctor_id."""
    values = dict(values)
    name = values.pop("doctor_name")
    if values["doctor_id"] is None:
        values["doctor_id"] = find_or_create(store, name)
    return values


def add_visit(store, person_id: int, values: dict) -> int:
    """Inside a transaction. A blank specialty and place come from the doctor's latest visit."""
    values = resolve_doctor(store, values)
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
    values, errors = {}, {}
    if request.method == "POST":
        values = request.form
        form = Form(request.form)
        details = read_visit(form)
        if not form.errors:
            with g.store.tx():
                if not g.store.use_form(form_key(request.form)):
                    return go("visits.index", person_id=person_id)
                visit_id = add_visit(g.store, person_id, details)
            return saved("flash.visit_saved", "visits.show", visit_id=visit_id)
        errors = form.errors
    return page("visit_form.html", 400 if errors else 200, person=person, visit=None, values=values,
                errors=errors, doctors=known(g.store), form_key=new_form_key())


@bp.route("/visits/<int:visit_id>/edit", methods=["GET", "POST"])
def edit(visit_id):
    visit = g.store.get("visits", visit_id)
    values, errors = {k: visit[k] or "" for k in visit.keys()}, {}
    values["doctor"] = str(visit["doctor_id"])
    if request.method == "POST":
        values = request.form
        form = Form(request.form)
        details = read_visit(form, latest=clock.today() if visit["status"] == "completed" else None)
        if not form.errors:
            with g.store.tx():
                g.store.update("visits", visit_id, **resolve_doctor(g.store, details))
                prune(g.store)
            return saved("flash.saved", "visits.show", visit_id=visit_id)
        errors = form.errors
    return page("visit_form.html", 400 if errors else 200, person=person_of(visit), visit=visit,
                values=values, errors=errors, doctors=known(g.store), form_key=new_form_key())


def _show(visit, status: int = 200, errors=None):
    person, doctor = person_of(visit), doctor_of(visit)
    chosen = chosen_reports(g.store, visit["id"])
    context = {"visit": visit, "person": person, "doctor": doctor, "chosen": chosen, "errors": errors or {},
               "today": clock.today().isoformat()}
    if visit["status"] == "completed":
        summary = build_summary(g.store, visit)
        return page("visit_done.html", status, summary=summary, text=summary_text(summary), **context)
    reports = g.store.query("SELECT * FROM reports WHERE family_id=:fid AND person_id=:p "
                            "ORDER BY report_date DESC, id DESC", {"p": person["id"]})
    return page("visit.html", status, questions=open_questions(g.store, person["id"]), reports=reports,
                chosen_ids={r["id"] for r in chosen}, **context)


@bp.get("/visits/<int:visit_id>")
def show(visit_id):
    return _show(g.store.get("visits", visit_id))


@bp.post("/visits/<int:visit_id>/reports")
def choose_reports(visit_id):
    visit = g.store.get("visits", visit_id)
    chosen = []
    for raw in request.form.getlist("report"):
        report = g.store.get("reports", raw)
        if report["person_id"] != visit["person_id"]:
            abort(404)
        chosen.append(report["id"])
    with g.store.tx():
        g.store.execute("DELETE FROM visit_reports WHERE family_id=:fid AND visit_id=:v", {"v": visit_id})
        for report_id in set(chosen):
            g.store.insert("visit_reports", visit_id=visit_id, report_id=report_id)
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
