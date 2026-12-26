"""Home: what needs attention, for all people (architecture.md 5.10)."""
from datetime import timedelta

from flask import Blueprint, g

from . import clock
from .medicines import with_run_out
from .web import page

bp = Blueprint("home", __name__)

VISITS = ("SELECT v.*, d.name AS doctor, p.name AS person, "
          "(SELECT COUNT(*) FROM reports r WHERE r.family_id=v.family_id AND r.visit_id=v.id) AS photos "
          "FROM visits v JOIN doctors d ON d.id=v.doctor_id AND d.family_id=v.family_id "
          "JOIN persons p ON p.id=v.person_id AND p.family_id=v.family_id WHERE v.family_id=:fid ")
ORDER = " ORDER BY v.visit_date, COALESCE(v.visit_time, '00:00'), v.id"


@bp.get("/")
def home():
    from .start import next_step
    today = clock.today()
    iso, soon = today.isoformat(), (today + timedelta(days=7)).isoformat()
    persons = g.store.query("SELECT * FROM persons WHERE family_id=:fid ORDER BY created_at, id")
    planned = g.store.query(VISITS + "AND v.status='planned' AND v.visit_date>=:today" + ORDER, {"today": iso})
    past = g.store.query(VISITS + "AND v.status='planned' AND v.visit_date<:today" + ORDER, {"today": iso})
    details = g.store.query(VISITS + "AND v.status='completed' AND v.details_done=0 "
                            "AND (v.doctor_said IS NULL OR v.medicines_reviewed=0)" + ORDER)
    follow_ups = g.store.query(
        "SELECT f.*, p.name AS person FROM follow_ups f "
        "JOIN persons p ON p.id=f.person_id AND p.family_id=f.family_id "
        "WHERE f.family_id=:fid AND f.done_at IS NULL AND f.due_date<=:soon ORDER BY f.due_date, f.id",
        {"soon": soon})
    medicines = [with_run_out(m, today) for m in g.store.query(
        "SELECT m.*, p.name AS person FROM medicines m JOIN persons p ON p.id=m.person_id AND p.family_id=m.family_id "
        "WHERE m.family_id=:fid AND m.status='current' AND m.stock_milli IS NOT NULL")]
    buy = sorted((m for m in medicines if m.get("buy_soon")), key=lambda m: (m["run_out"], m["name"]))
    finish = None
    if persons and g.store.family()["first_brief_at"] is None:
        finish = next_step(persons[0]["id"])
    return page("home.html", persons=persons, after=past, next=planned[0] if planned else None,
                later=planned[1:], details=details, follow_ups=follow_ups, buy=buy, finish=finish, today=iso)
