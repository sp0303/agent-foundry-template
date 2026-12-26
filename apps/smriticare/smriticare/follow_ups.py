"""Things to do after a visit, each with an owner and a date."""
from datetime import timedelta

from flask import Blueprint, g, request

from . import clock, versions
from .fmt import day
from .forms import LONG, Form, form_key, new_form_key
from .visits import calendar_response
from .web import member_names, page, person_of, saved

bp = Blueprint("follow_ups", __name__)

SELECT = ("SELECT f.*, p.name AS person, v.visit_date, d.name AS doctor FROM follow_ups f "
          "JOIN persons p ON p.id=f.person_id AND p.family_id=f.family_id "
          "LEFT JOIN visits v ON v.id=f.visit_id AND v.family_id=f.family_id "
          "LEFT JOIN doctors d ON d.id=v.doctor_id AND d.family_id=v.family_id WHERE f.family_id=:fid ")


LABELS = {"task": "follow_up.what", "owner_name": "follow_up.who", "due_date": "follow_up.when"}


def read(form: Form) -> dict:
    return {"task": form.text("task", LONG, required=True),
            "owner_name": form.text("owner_name") or g.user["display_name"],
            "due_date": form.day("due_date", required=True)}


def _show(status=200, errors=None, values=None, adding_for=None):
    today = clock.today().isoformat()
    pending = g.store.query(SELECT + "AND f.done_at IS NULL ORDER BY f.due_date, f.id")
    return page(
        "follow_ups.html", status,
        overdue=[f for f in pending if f["due_date"] < today],
        coming=[f for f in pending if f["due_date"] >= today],
        done=g.store.query(SELECT + "AND f.done_at IS NOT NULL ORDER BY f.done_at DESC, f.id DESC"),
        persons=g.store.query("SELECT id, name FROM persons WHERE family_id=:fid ORDER BY created_at, id"),
        today=today, soon=(clock.today() + timedelta(days=7)).isoformat(), members=member_names(),
        errors=errors or {}, values=values or {}, adding_for=adding_for, form_key=new_form_key())


@bp.get("/follow-ups")
def index():
    return _show()


@bp.post("/people/<int:person_id>/follow-ups")
def add(person_id):
    g.store.get("persons", person_id)
    form = Form(request.form)
    values = read(form)
    if form.errors:
        return _show(400, form.errors, request.form, person_id)
    with g.store.tx():
        if g.store.use_form(form_key(request.form)):
            g.store.insert("follow_ups", person_id=person_id, created_at=clock.now(), **values)
    return saved("flash.follow_up_saved", "follow_ups.index")


@bp.route("/follow-ups/<int:follow_up_id>/edit", methods=["GET", "POST"])
def edit(follow_up_id):
    follow_up = g.store.get("follow_ups", follow_up_id)
    values, errors, conflict = dict(follow_up), {}, None
    base = versions.snapshot({key: follow_up[key] for key in LABELS})
    if request.method == "POST":
        values, base = request.form, request.form.get("base", base)
        form = Form(request.form)
        changes = read(form)
        if not form.errors:
            with g.store.tx():
                follow_up = g.store.get("follow_ups", follow_up_id)
                conflict = versions.check(g.store, "follow_ups", follow_up_id,
                                          {key: follow_up[key] for key in LABELS}, changes, request.form, LABELS,
                                          lambda key, value: day(value) if key == "due_date" and value else value)
                if conflict is None:
                    g.store.update("follow_ups", follow_up_id, **changes)
                    versions.touch(g.store, "follow_ups", follow_up_id)
            if conflict is None:
                return saved("flash.saved", "follow_ups.index")
            values, base = conflict["values"], conflict["base"]
        errors = form.errors
    return page("follow_up_form.html", 409 if conflict else 400 if errors else 200, follow_up=follow_up,
                person=person_of(follow_up), values=values, errors=errors, conflict=conflict, base=base,
                members=member_names())


def _back() -> str:
    return "home.home" if request.form.get("back") == "home" else "follow_ups.index"


@bp.post("/follow-ups/<int:follow_up_id>/done")
def done(follow_up_id):
    g.store.get("follow_ups", follow_up_id)
    with g.store.tx():
        g.store.execute("UPDATE follow_ups SET done_at=:now, done_by=:by "
                        "WHERE family_id=:fid AND id=:id AND done_at IS NULL",
                        {"now": clock.now(), "by": g.user["display_name"], "id": follow_up_id})
    return saved("flash.follow_up_done", _back())


@bp.post("/follow-ups/<int:follow_up_id>/undone")
def undone(follow_up_id):
    g.store.get("follow_ups", follow_up_id)
    with g.store.tx():
        g.store.update("follow_ups", follow_up_id, done_at=None, done_by=None)
    return saved("flash.follow_up_undone", _back())


@bp.post("/follow-ups/<int:follow_up_id>/delete")
def delete(follow_up_id):
    with g.store.tx():
        g.store.delete("follow_ups", follow_up_id)
    return saved("flash.follow_up_deleted", "follow_ups.index")


@bp.get("/follow-ups/<int:follow_up_id>/calendar.ics")
def calendar_file(follow_up_id):
    follow_up = g.store.get("follow_ups", follow_up_id)
    return calendar_response(f"followup-{follow_up_id}", "task", summary=follow_up["task"],
                             day=follow_up["due_date"], time=None)


