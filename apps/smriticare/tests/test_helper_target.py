"""Tests for helper_rules.target() and ASK policy."""
from flask import g

from conftest import Browser, PDF
from smriticare import db, helper_rules
from smriticare.store import FamilyStore


def _call_target(app, fid, path, values=None):
    with app.test_request_context(path, method="POST"):
        db.open(fid)
        try:
            g.store = FamilyStore(fid)
            return helper_rules.target(path, values or {})
        finally:
            db.close()


def test_wrapup_follow_ups_must_ask():
    assert helper_rules.ACTIONS["wrapup.part_follow_ups"] == "ask"


def test_every_ask_rule_returns_target_line(app):
    owner = Browser(app).signup(login="meera", family="Kulkarni")
    person = owner.add_person("Savitri Kulkarni")
    med = owner.add_medicine(
        person,
        "Telmisartan",
        strength="40 mg",
        morning="1",
        afternoon="0",
        night="0",
    )
    visit = owner.add_visit(person, "2027-01-04", doctor="Dr Sudha Menon")
    doctor = owner.value("SELECT doctor_id FROM visits WHERE id=?", visit)
    owner.upload(person, PDF, title="HbA1c report", date="2027-01-02")
    report = owner.newest("reports")
    question = owner.add_question(person, "Why are feet swelling?")
    follow_up = owner.add_follow_up(person, "Book eye check", due="2027-01-10", who="Rohan")
    owner.invite()
    invite = owner.newest("invites")

    mdb = db.mongo(app.config)
    fid = mdb["families"].find_one({"tables.families.name": "Kulkarni"})["_id"]

    # Exact example format for an existing medicine.
    med_line = _call_target(app, fid, f"/medicines/{med}/change")
    assert med_line == "Savitri Kulkarni: Telmisartan, 40 mg, morning 1"

    cases = {
        "people.new": ("/people/new", {"name": "Madhav Kulkarni"}),
        "people.edit": (f"/people/{person}/edit", {}),
        "people.delete": (f"/people/{person}/delete", {}),
        "medicines.new": (
            f"/people/{person}/medicines/new",
            {"name": "Metformin", "strength": "500 mg", "morning": "1", "night": "1"},
        ),
        "medicines.change_page": (f"/medicines/{med}/change", {}),
        "medicines.stop_page": (f"/medicines/{med}/stop", {}),
        "medicines.correct_page": (f"/medicines/{med}/correct", {}),
        "medicines.undo_stop_post": (f"/medicines/{med}/undo-stop", {}),
        "medicines.void_post": (f"/medicines/{med}/void", {}),
        "medicines.stock_post": (f"/medicines/{med}/stock", {}),
        "doctors.edit": (f"/doctors/{doctor}/edit", {}),
        "visits.new": (
            f"/people/{person}/visits/new",
            {"doctor": str(doctor), "visit_date": "2027-01-15"},
        ),
        "visits.edit": (f"/visits/{visit}/edit", {}),
        "visits.choose_reports": (f"/visits/{visit}/reports", {}),
        "visits.delete": (f"/visits/{visit}/delete", {}),
        "visits.reopen": (f"/visits/{visit}/reopen", {}),
        "wrapup.part_photo": (f"/visits/{visit}/wrap-up/photo", {}),
        "wrapup.part_said": (f"/visits/{visit}/wrap-up/said", {}),
        "wrapup.part_medicines": (f"/visits/{visit}/wrap-up/medicines", {}),
        "wrapup.part_answers": (f"/visits/{visit}/wrap-up/answers", {}),
        "wrapup.part_follow_ups": (f"/visits/{visit}/wrap-up/follow-ups", {}),
        "wrapup.part_next": (f"/visits/{visit}/wrap-up/next", {}),
        "wrapup.finish": (f"/visits/{visit}/wrap-up/finish", {}),
        "reports.new": (
            f"/people/{person}/reports/new",
            {"title": "ECG report", "report_date": "2027-01-03"},
        ),
        "reports.edit": (f"/reports/{report}/edit", {}),
        "reports.delete": (f"/reports/{report}/delete", {}),
        "questions.edit": (f"/questions/{question}/edit", {}),
        "questions.delete": (f"/questions/{question}/delete", {}),
        "follow_ups.edit": (f"/follow-ups/{follow_up}/edit", {}),
        "follow_ups.delete": (f"/follow-ups/{follow_up}/delete", {}),
        "family.invite": ("/family/invites", {}),
        "family.withdraw": (f"/family/invites/{invite}/delete", {}),
    }

    ask_rules = {name for name, mode in helper_rules.ACTIONS.items() if mode == "ask"}
    assert set(cases) == ask_rules

    for endpoint, (path, values) in cases.items():
        line = _call_target(app, fid, path, values)
        assert line, f"{endpoint} returned empty target"
        assert "\n" not in line, f"{endpoint} must be one line"

    # Details included for visits and reports.
    visit_line = _call_target(app, fid, f"/visits/{visit}/edit")
    assert "Savitri Kulkarni" in visit_line
    assert "Dr Sudha Menon" in visit_line
    assert "4 Jan 2027" in visit_line

    report_line = _call_target(app, fid, f"/reports/{report}/delete")
    assert "Savitri Kulkarni" in report_line
    assert "HbA1c report" in report_line


def test_target_returns_empty_for_unknown_or_other_family(app):
    owner1 = Browser(app).signup(login="meera", family="Kulkarni")
    person1 = owner1.add_person("Savitri")
    med1 = owner1.add_medicine(person1, "Telmisartan", strength="40 mg", morning="1")
    visit1 = owner1.add_visit(person1, "2027-01-04", doctor="Dr Menon")

    Browser(app).signup(login="anita", family="Desai")
    mdb = db.mongo(app.config)
    fid2 = mdb["families"].find_one({"tables.families.name": "Desai"})["_id"]

    # Family 2 cannot read targets for Family 1 records.
    assert _call_target(app, fid2, f"/people/{person1}/edit") == ""
    assert _call_target(app, fid2, f"/medicines/{med1}/change") == ""
    assert _call_target(app, fid2, f"/visits/{visit1}/edit") == ""
    # Unknown paths / IDs return "".
    assert _call_target(app, fid2, "/medicines/9999999/stop") == ""
    assert _call_target(app, fid2, "/does-not-exist") == ""
    assert _call_target(app, fid2, "/family/delete") == ""
