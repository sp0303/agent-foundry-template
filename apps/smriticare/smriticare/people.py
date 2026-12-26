"""The people being cared for."""
import logging
import re

from flask import Blueprint, current_app, g, request

from . import clock, files, versions
from .auth import CONSENT_VERSION
from .forms import NOTES, Form, form_key, new_form_key
from .text import t
from .web import go, owner_required, page, saved

bp = Blueprint("people", __name__)

SEXES = ("female", "male", "other")
BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")
CONSENT = ("patient_agreed", "decides_for_patient")
log = logging.getLogger("smriticare")


PERSON_LABELS = {"name": "person.name", "birth_year": "person.birth_year", "sex": "person.sex",
                 "blood_group": "person.blood_group", "allergies": "person.allergies",
                 "conditions": "person.conditions", "emergency_name": "person.emergency_name",
                 "emergency_phone": "person.emergency_phone"}


def _shape(person) -> dict:
    return {key: "" if person[key] is None else str(person[key]) for key in PERSON_LABELS}


def _shown(key: str, value: str) -> str:
    return t(f"sex.{value}") if key == "sex" and value else value


def plan_limits(store) -> dict:
    plans = current_app.config["PLANS"]
    plan = store.family()["plan"]
    if plan not in plans:
        log.warning("family %s has an unknown plan; using 'free'", store.family_id)
    return plans.get(plan, plans["free"])


class PlanFull(Exception):
    """The family's plan has no room for another person (HTTP 409)."""

    def __init__(self, limit: int):
        super().__init__("plan limit")
        self.limit = limit


def person_count(store) -> int:
    return store.one("SELECT COUNT(*) AS n FROM persons WHERE family_id=:fid")["n"]


def read_person(form: Form, adding: bool) -> dict:
    adults = clock.today().year - 18
    birth_raw = (form.data.get("birth_year") or "").strip()
    birth = form.whole("birth_year", 1900, adults)
    if "birth_year" in form.errors and re.fullmatch(r"[0-9]{4}", birth_raw) and adults < int(birth_raw) <= clock.today().year:
        form.errors["birth_year"] = t("person.error.adults_only")
    values = {
        "name": form.text("name", required=True),
        "birth_year": birth,
        "sex": form.choice("sex", SEXES),
        "blood_group": form.choice("blood_group", BLOOD_GROUPS),
        "allergies": form.long("allergies", NOTES),
        "conditions": form.long("conditions", NOTES),
        "emergency_name": form.text("emergency_name"),
        "emergency_phone": form.text("emergency_phone"),
    }
    if adding:
        form.ticked("adult", "person.error.adult_box")
        values["consent_basis"] = form.choice("consent_basis", CONSENT)
        if values["consent_basis"] is None:
            form.errors["consent_basis"] = t("person.error.consent")
    return values


def add_person(store, values: dict, by: str) -> int:
    """Inside a transaction, so the plan limit cannot be passed by two adds at once."""
    limit = plan_limits(store)["people"]
    if person_count(store) >= limit:
        raise PlanFull(limit)
    now = clock.now()
    return store.insert("persons", **values, consent_by=by, consent_version=CONSENT_VERSION,
                        consent_at=now, created_at=now)


def counts(store, person_id: int) -> dict:
    today = clock.today().isoformat()
    row = store.one(
        "SELECT "
        "(SELECT COUNT(*) FROM visits WHERE family_id=:fid AND person_id=:p) AS visits, "
        "(SELECT COUNT(*) FROM visits WHERE family_id=:fid AND person_id=:p AND status='planned' "
        "   AND visit_date>=:today) AS upcoming, "
        "(SELECT COUNT(*) FROM medicines WHERE family_id=:fid AND person_id=:p AND status='current') AS taking, "
        "(SELECT COUNT(*) FROM questions WHERE family_id=:fid AND person_id=:p AND answered_at IS NULL) AS questions, "
        "(SELECT COUNT(*) FROM reports WHERE family_id=:fid AND person_id=:p) AS reports",
        {"p": person_id, "today": today})
    return dict(row)


@bp.get("/people")
def index():
    from .medicines import with_run_out
    people = []
    for person in g.store.query("SELECT * FROM persons WHERE family_id=:fid ORDER BY created_at, id"):
        medicines = g.store.query("SELECT * FROM medicines WHERE family_id=:fid AND person_id=:p "
                                  "AND status='current'", {"p": person["id"]})
        people.append({"person": person, **counts(g.store, person["id"]),
                       "buy": sum(1 for m in medicines if with_run_out(m).get("buy_soon"))})
    limit = plan_limits(g.store)["people"]
    return page("people.html", people=people, full=len(people) >= limit, limit=limit)


@bp.route("/people/new", methods=["GET", "POST"])
def new():
    limit = plan_limits(g.store)["people"]
    if request.method == "GET" and person_count(g.store) >= limit:
        return page("people_full.html", 409, limit=limit)
    values, errors = {}, {}
    if request.method == "POST":
        values = request.form
        form = Form(request.form)
        person = read_person(form, adding=True)
        if not form.errors:
            with g.store.tx():
                if not g.store.use_form(form_key(request.form)):
                    return go("people.index")
                person_id = add_person(g.store, person, g.user["display_name"])
            return saved("flash.person_saved", "people.show", person_id=person_id)
        errors = form.errors
    return page("person_form.html", 400 if errors else 200, person=None, values=values, errors=errors,
                form_key=new_form_key(), sexes=SEXES, blood_groups=BLOOD_GROUPS)


@bp.get("/people/<int:person_id>")
def show(person_id):
    from .medicines import with_run_out
    person = g.store.get("persons", person_id)
    buy = sum(1 for m in g.store.query(
        "SELECT * FROM medicines WHERE family_id=:fid AND person_id=:p AND status='current'", {"p": person_id})
        if with_run_out(m).get("buy_soon"))
    return page("person.html", person=person, buy=buy, **counts(g.store, person_id))


@bp.route("/people/<int:person_id>/edit", methods=["GET", "POST"])
def edit(person_id):
    person = g.store.get("persons", person_id)
    values, errors, conflict = {k: person[k] if person[k] is not None else "" for k in person.keys()}, {}, None
    base = versions.snapshot(_shape(person))
    if request.method == "POST":
        values, base = request.form, request.form.get("base", base)
        form = Form(request.form)
        changes = read_person(form, adding=False)
        if not form.errors:
            with g.store.tx():
                person = g.store.get("persons", person_id)
                conflict = versions.check(g.store, "persons", person_id, _shape(person), changes, request.form,
                                          PERSON_LABELS, _shown)
                if conflict is None:
                    g.store.update("persons", person_id, **changes)
                    versions.touch(g.store, "persons", person_id)
            if conflict is None:
                return saved("flash.saved", "people.show", person_id=person_id)
            values, base = conflict["values"], conflict["base"]
        errors = form.errors
    return page("person_form.html", 409 if conflict else 400 if errors else 200, person=person, values=values,
                errors=errors, conflict=conflict, base=base, form_key=new_form_key(), sexes=SEXES,
                blood_groups=BLOOD_GROUPS)


@bp.route("/people/<int:person_id>/delete", methods=["GET", "POST"])
@owner_required
def delete(person_id):
    from .doctors import prune
    person = g.store.get("persons", person_id)
    errors = {}
    if request.method == "POST":
        typed = (request.form.get("name") or "").strip()
        if typed.casefold() == person["name"].casefold():
            with g.store.tx():
                stored = [r["stored_name"] for r in g.store.query(
                    "SELECT stored_name FROM reports WHERE family_id=:fid AND person_id=:p", {"p": person_id})]
                g.store.delete("persons", person_id)
                prune(g.store)
            for name in stored:
                files.remove(current_app.config["DATA_DIR"], g.store.family_id, name)
            return saved("flash.person_deleted", "people.index")
        errors = {"name": t("person.error.name_mismatch")}
    return page("person_delete.html", 400 if errors else 200, person=person, errors=errors,
                **counts(g.store, person_id))
