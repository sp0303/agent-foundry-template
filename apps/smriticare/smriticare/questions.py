"""The running list of questions for each person."""
from flask import Blueprint, g, request

from . import clock, versions
from .forms import LONG, TELL, Form, form_key, new_form_key
from .text import t
from .web import page, person_of, saved

bp = Blueprint("questions", __name__)
LABELS = {"edit_text": "question.label", "answer": "question.answer"}


def add(store, person_id: int, text: str, by: str) -> int:
    """Inside a transaction."""
    return store.insert("questions", person_id=person_id, text=text, asked_by=by, created_at=clock.now())


def _shape(question) -> dict:
    shape = {"edit_text": question["text"]}
    if question["answered_at"] is not None:
        shape["answer"] = question["answer"]
    return shape


def _rows(rows) -> list:
    return [{**dict(row), "base": versions.snapshot(_shape(row))} for row in rows]


def _show(person, status=200, errors=None, values=None, editing=None, conflict=None):
    params = {"p": person["id"]}
    opened = g.store.query("SELECT * FROM questions WHERE family_id=:fid AND person_id=:p AND answered_at IS NULL "
                           "ORDER BY created_at, id", params)
    answered = g.store.query(
        "SELECT q.*, v.visit_date, d.name AS doctor FROM questions q "
        "LEFT JOIN visits v ON v.id=q.answered_visit_id AND v.family_id=q.family_id "
        "LEFT JOIN doctors d ON d.id=v.doctor_id AND d.family_id=v.family_id "
        "WHERE q.family_id=:fid AND q.person_id=:p AND q.answered_at IS NOT NULL "
        "ORDER BY q.answered_at DESC, q.id DESC", params)
    return page("questions.html", status, person=person, open=_rows(opened), answered=_rows(answered),
                errors=errors or {}, values=values or {}, editing=editing, conflict=conflict,
                form_key=new_form_key())


@bp.route("/people/<int:person_id>/questions", methods=["GET", "POST"])
def index(person_id):
    person = g.store.get("persons", person_id)
    if request.method == "POST":
        form = Form(request.form)
        text = form.long("text", LONG, required=True)
        if form.errors:
            return _show(person, 400, form.errors, request.form)
        with g.store.tx():
            if g.store.use_form(form_key(request.form)):
                add(g.store, person_id, text, g.user["display_name"])
        return saved("flash.question_saved", "questions.index", person_id=person_id)
    return _show(person)


@bp.post("/questions/<int:question_id>/edit")
def edit(question_id):
    question = g.store.get("questions", question_id)
    form = Form(request.form)
    text = form.long("edit_text", LONG, required=True)
    changes = {"text": text}
    if question["answered_at"] is not None:
        changes["answer"] = form.long("answer", TELL, required=True)
    if form.errors:
        return _show(person_of(question), 400, form.errors, request.form, editing=question_id)
    with g.store.tx():
        question = g.store.get("questions", question_id)
        mine = {"edit_text": text}
        if "answer" in changes:
            mine["answer"] = changes["answer"]
        conflict = versions.check(g.store, "questions", question_id, _shape(question), mine, request.form,
                                  {key: label for key, label in LABELS.items() if key in mine})
        if conflict is None:
            g.store.update("questions", question_id, **changes)
            versions.touch(g.store, "questions", question_id)
    if conflict:
        values = {**conflict["values"], "base": conflict["base"]}
        return _show(person_of(question), 409, values=values, editing=question_id, conflict=conflict)
    return saved("flash.saved", "questions.index", person_id=question["person_id"])


@bp.post("/questions/<int:question_id>/delete")
def delete(question_id):
    question = g.store.get("questions", question_id)
    with g.store.tx():
        removed = g.store.execute("DELETE FROM questions WHERE family_id=:fid AND id=:q AND answered_at IS NULL",
                                  {"q": question_id})
    if not removed:
        return _show(person_of(question), 409, {"form": t("question.error.answered")})
    return saved("flash.question_deleted", "questions.index", person_id=question["person_id"])


