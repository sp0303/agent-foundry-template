""""I have a visit soon": person, visit, medicines, one question, then the brief.
Each step saves on its own, and a step already done is skipped (architecture.md 5.5)."""
from flask import Blueprint, g, request, url_for
from werkzeug.utils import redirect

from . import clock, medicines, questions
from .forms import LONG, Form, clean, form_key, new_form_key, row_indexes
from .people import add_person, read_person
from .visits import add_visit
from .web import go, page

bp = Blueprint("start", __name__)


def _over() -> bool:
    return g.store.family()["first_brief_at"] is not None


def _has(table: str, person_id: int) -> bool:
    return g.store.one(f"SELECT 1 FROM {table} WHERE family_id=:fid AND person_id=:p LIMIT 1",
                       {"p": person_id}) is not None


def _brief_url(person_id: int) -> str:
    visit = g.store.one("SELECT id FROM visits WHERE family_id=:fid AND person_id=:p AND status='planned' "
                        "AND visit_date>=:today ORDER BY visit_date, COALESCE(visit_time,'00:00'), id LIMIT 1",
                        {"p": person_id, "today": clock.today().isoformat()})
    return url_for("visits.brief", visit_id=visit["id"], first=1) if visit else url_for("home.home")


def next_step(person_id: int) -> str:
    """Where "Finish your brief" goes: the first step not filled in, else the brief."""
    for table, endpoint in (("visits", "start.visit"), ("medicines", "start.medicines_step"),
                            ("questions", "start.question")):
        if not _has(table, person_id):
            return url_for(endpoint, person_id=person_id)
    return _brief_url(person_id)


@bp.get("/start")
def start():
    if _over():
        return go("home.home")
    return page("start.html")


@bp.route("/start/person", methods=["GET", "POST"])
def person():
    if _over():
        return go("home.home")
    existing = g.store.one("SELECT id FROM persons WHERE family_id=:fid ORDER BY created_at, id LIMIT 1")
    if existing:
        return go("start.visit", person_id=existing["id"])
    values, errors = {}, {}
    if request.method == "POST":
        values = request.form
        form = Form(request.form)
        details = read_person(form, adding=True)
        if not form.errors:
            with g.store.tx():
                if not g.store.use_form(form_key(request.form)):
                    return go("home.home")
                person_id = add_person(g.store, details, g.user["display_name"])
            return go("start.visit", person_id=person_id)
        errors = form.errors
    return page("start_person.html", 400 if errors else 200, values=values, errors=errors,
                form_key=new_form_key())


@bp.route("/start/<int:person_id>/visit", methods=["GET", "POST"])
def visit(person_id):
    record = g.store.get("persons", person_id)
    if _over():
        return go("home.home")
    if _has("visits", person_id):
        return go("start.medicines_step", person_id=person_id)
    values, errors = {}, {}
    if request.method == "POST":
        values = request.form
        form = Form(request.form)
        details = {"doctor_id": None, "doctor_name": form.text("doctor_name", required=True),
                   "specialty": None, "place": None,
                   "visit_date": form.day("visit_date", required=True, earliest=clock.today()),
                   "visit_time": form.clock_time("visit_time"), "reason": None, "tell_doctor": None}
        if not form.errors:
            with g.store.tx():
                if g.store.use_form(form_key(request.form)):
                    add_visit(g.store, person_id, details)
            return go("start.medicines_step", person_id=person_id)
        errors = form.errors
    return page("start_visit.html", 400 if errors else 200, person=record, values=values, errors=errors,
                form_key=new_form_key(), today=clock.today().isoformat())


@bp.route("/start/<int:person_id>/medicines", methods=["GET", "POST"])
def medicines_step(person_id):
    record = g.store.get("persons", person_id)
    if _over():
        return go("home.home")
    if _has("medicines", person_id):
        return go("start.question", person_id=person_id)
    values, errors = {}, {}
    if request.method == "POST":
        if "skip" in request.form:
            return go("start.question", person_id=person_id)
        values = request.form
        form = Form(request.form)
        rows = []
        for index in row_indexes(request.form, "med"):
            prefix = f"med-{index}-"
            names = ("name", "strength", "morning", "afternoon", "night", "other")
            if any(clean(request.form.get(prefix + name)) for name in names):
                rows.append(medicines.read_medicine(form, prefix))
        if not rows and not form.errors:
            form.fail("med-0-name", "start.error.no_medicine")
        if not form.errors:
            with g.store.tx():
                if g.store.use_form(form_key(request.form)):
                    for row in rows:
                        medicines.add(g.store, person_id, {**row, "stock_milli": None, "stock_date": None},
                                      by=g.user["display_name"])
            return go("start.question", person_id=person_id)
        errors = form.errors
    return page("start_medicines.html", 400 if errors else 200, person=record, values=values, errors=errors,
                form_key=new_form_key())


@bp.route("/start/<int:person_id>/question", methods=["GET", "POST"])
def question(person_id):
    record = g.store.get("persons", person_id)
    if _over():
        return go("home.home")
    if _has("questions", person_id):
        return redirect(_brief_url(person_id), 303)
    values, errors = {}, {}
    if request.method == "POST":
        values = request.form
        form = Form(request.form)
        text = form.long("text", LONG)
        if not form.errors:
            if text:
                with g.store.tx():
                    if g.store.use_form(form_key(request.form)):
                        questions.add(g.store, person_id, text, g.user["display_name"])
            return redirect(_brief_url(person_id), 303)
        errors = form.errors
    return page("start_question.html", 400 if errors else 200, person=record, values=values, errors=errors,
                form_key=new_form_key())
