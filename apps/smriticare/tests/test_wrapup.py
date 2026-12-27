"""After the visit (A6, A15, A16)."""
import io
import re

from conftest import JPG, PDF, text
from smriticare.wrapup import said_hash


def setup(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, strength="500 mg", morning="1", night="1", start_date=now.day(-100))
    other = owner.add_medicine(person, "Calcium", strength="500 mg", afternoon="1", start_date=now.day(-100))
    visit = owner.add_visit(person, now.day(), specialty="diabetes", place="Lakeside Clinic")
    return person, medicine, other, visit


def status(owner, visit):
    return owner.value("SELECT status FROM visits WHERE id=?", visit)


def photo(owner, visit, content=JPG, field="photo", expect=303, key=None):
    data = {field: (io.BytesIO(content), "slip.jpg")}
    if key:
        data["form_key"] = key
    return owner.wrap(visit, "photo", data, status=expect, content_type="multipart/form-data")


def test_photo_only_completes_the_visit_and_details_can_follow(owner, now):
    person, medicine, other, visit = setup(owner, now)
    assert "Take a photo of the prescription" in owner.page(f"/visits/{visit}/wrap-up")
    photo(owner, visit, key="c" * 32)
    photo(owner, visit, key="c" * 32)  # the same form again adds nothing
    assert status(owner, visit) == "completed"
    report = owner.sql("SELECT * FROM reports")
    assert len(report) == 1 and report[0]["kind"] == "prescription" and report[0]["visit_id"] == visit
    assert report[0]["title"] == "Prescription, Dr Sudha Menon, 4 Jan 2027"
    page = owner.page(f"/visits/{visit}/wrap-up")
    assert "Photo saved. You can go now." in page and "Not added yet" in page
    assert "Prescription, Dr Sudha Menon, 4 Jan 2027" in owner.page(f"/visits/{visit}")
    summary = text(owner.get(f"/visits/{visit}"))
    assert "Not added yet" in summary and "The prescription photo is saved in SmritiCare." in summary
    assert "photo saved. Add details when you have time." in owner.page("/")

    photo(owner, visit, PDF, field="file")
    owner.wrap(visit, "said", {"said": "Better.", "seen": said_hash(None)})
    owner.wrap(visit, "medicines", {"changed_any": "no"})
    assert "photo saved. Add details" not in owner.page("/")
    owner.wrap(visit, "follow-ups", {"fu-0-task": "Eye check", "fu-0-due": now.day(10)})
    owner.wrap(visit, "next", {"next_date": now.day(90), "next_time": "11:30", "next_question": "Fasting?"})
    owner.ok(f"/visits/{visit}/wrap-up/finish")
    assert owner.value("SELECT details_done FROM visits WHERE id=?", visit) == 1
    assert owner.value("SELECT COUNT(*) FROM reports") == 2


def test_next_alone_does_not_complete_and_empty_parts_are_refused(owner, now):
    person, medicine, other, visit = setup(owner, now)
    owner.wrap(visit, "next", {"next_question": "Fasting?"})
    assert status(owner, visit) == "planned"
    assert owner.value("SELECT COUNT(*) FROM questions") == 1
    empty = [("said", {"said": "  "}), ("medicines", {}), ("answers", {}), ("follow-ups", {"fu-0-who": "Me"}),
             ("next", {}), ("finish", {})]
    for part, data in empty:
        owner.wrap(visit, part, data, status=400)
    owner.wrap(visit, "photo", {}, status=400)
    assert status(owner, visit) == "planned"


def test_no_part_before_the_visit_date(owner, now):
    person = owner.add_person()
    visit = owner.add_visit(person, now.day(1))
    response = owner.wrap(visit, "said", {"said": "x", "seen": said_hash(None)}, status=400)
    assert "Add what happened from that day." in text(response)
    owner.wrap(visit, "next", {"next_question": "q"}, status=400)
    owner.wrap(visit, "finish", status=400)
    assert "Add what happened from that day." in owner.page(f"/visits/{visit}/wrap-up")


def row(owner, medicine, action, **extra):
    fields = {f"med-{medicine}-action": action, f"med-{medicine}-seen": owner.seen(medicine)}
    fields.update({f"med-{medicine}-{key}": value for key, value in extra.items()})
    return fields


def test_medicine_changes_all_or_nothing_and_sent_twice(owner, now):
    person, medicine, other, visit = setup(owner, now)
    bad = {"changed_any": "yes", **row(owner, medicine, "changed", strength="500 mg", morning="1", afternoon="1",
                                       night="1"),
           **row(owner, other, "stopped", date=now.day(-200))}  # before its start date
    response = owner.wrap(visit, "medicines", bad, status=400)
    assert "cannot be before" in text(response) and f"med-{other}-date" in text(response)
    assert owner.value("SELECT units_milli FROM medicines WHERE id=?", medicine) == 2000
    assert owner.value("SELECT medicines_reviewed FROM visits WHERE id=?", visit) == 0
    assert status(owner, visit) == "planned"

    good = {"changed_any": "yes", "form_key": "d" * 32,
            **row(owner, medicine, "changed", strength="500 mg", morning="1", afternoon="1", night="1"),
            **row(owner, other, "stopped", reason="course finished"),
            "new-0-name": "Vitamin B12", "new-0-night": "1"}
    owner.wrap(visit, "medicines", good)
    events = owner.value("SELECT COUNT(*) FROM medicine_events")
    owner.wrap(visit, "medicines", good)
    assert owner.value("SELECT COUNT(*) FROM medicine_events") == events
    assert owner.value("SELECT COUNT(*) FROM medicines") == 3
    new = owner.sql("SELECT * FROM medicines WHERE name='Vitamin B12'")[0]
    assert new["prescriber"] == "Dr Sudha Menon" and new["start_date"] == now.day()


def test_no_changes_cannot_hide_marked_changes(owner, now):
    person, medicine, other, visit = setup(owner, now)
    response = owner.wrap(visit, "medicines", {"changed_any": "no", **row(owner, medicine, "stopped")}, status=400)
    assert "You chose No changes" in text(response)
    owner.wrap(visit, "medicines", {"changed_any": "yes", **row(owner, medicine, "same")}, status=400)
    assert owner.value("SELECT status FROM medicines WHERE id=?", medicine) == "current"


def test_stale_medicine_row_is_refused(owner, now):
    person, medicine, other, visit = setup(owner, now)
    data = {"changed_any": "yes", **row(owner, medicine, "stopped")}
    owner.change(medicine, now.day(), strength="850 mg", morning="1", night="1")
    owner.wrap(visit, "medicines", data, status=409)
    assert owner.value("SELECT status FROM medicines WHERE id=?", medicine) == "current"


def test_two_people_writing_what_the_doctor_said(owner, now):
    person, medicine, other, visit = setup(owner, now)
    seen = said_hash(None)
    owner.wrap(visit, "said", {"said": "First version", "seen": seen})
    owner.wrap(visit, "said", {"said": "First version", "seen": seen})  # double tap
    response = owner.wrap(visit, "said", {"said": "Second version", "seen": seen}, status=409)
    assert "First version" in text(response) and "Second version" in text(response)
    assert owner.value("SELECT doctor_said FROM visits WHERE id=?", visit) == "First version"
    owner.wrap(visit, "said", {"said": "Second version", "seen": said_hash("First version")})


def test_answered_questions_leave_the_next_brief(owner, now):
    person, medicine, other, visit = setup(owner, now)
    answered = owner.add_question(person, "When is the eye check?")
    owner.add_question(person, "Can she fast?")
    owner.wrap(visit, "answers", {f"answer-{answered}": "This month.", })
    # a different second answer is a conflict to decide, never discarded as "Saved"
    owner.wrap(visit, "answers", {f"answer-{answered}": "Changed by a second send"}, status=409)
    assert owner.value("SELECT answer FROM questions WHERE id=?", answered) == "This month."
    brief = owner.page(f"/visits/{owner.add_visit(person, now.day(30))}/brief")
    assert "Can she fast?" in brief and "eye check" not in brief
    assert "This month." in owner.page(f"/people/{person}/questions")
    owner.ok(f"/questions/{answered}/delete", status=409)
    owner.edit(f"/questions/{answered}/edit", {"edit_text": "When is the eye check?", "answer": "Next month."}, f"/people/{person}/questions")
    owner.edit(f"/questions/{answered}/edit", {"edit_text": "x", "answer": ""}, f"/people/{person}/questions", status=400)


def test_wrap_up_as_text(owner, now):
    person, medicine, other, visit = setup(owner, now)
    question = owner.add_question(person, "When is the next eye check due?")
    owner.wrap(visit, "said", {"said": "Sugar is better *than* last time.", "seen": said_hash(None)})
    owner.wrap(visit, "medicines", {
        "changed_any": "yes",
        **row(owner, medicine, "changed", strength="500 mg", morning="1", afternoon="1", night="1"),
        **row(owner, other, "stopped", reason="course finished")})
    owner.wrap(visit, "answers", {f"answer-{question}": "This month."})
    owner.wrap(visit, "follow-ups", {"fu-0-task": "book eye check", "fu-0-who": "Rohan", "fu-0-due": now.day(11),
                                     "fu-1-task": "collect report", "fu-1-due": now.day(2)})
    owner.wrap(visit, "next", {"next_date": now.day(91), "next_time": "11:30"})
    page = owner.page(f"/visits/{visit}")
    message = re.search(r'<textarea id="summary-text"[^>]*>(.*?)</textarea>', page, re.S)[1]
    assert message == """*Savitri: visit to Dr Sudha Menon*
Mon 4 Jan 2027, diabetes, Lakeside Clinic

*What the doctor said*
Sugar is better ∗than∗ last time.

*Medicine changes*
- Changed Metformin 500 mg: 1-0-1 to 1-1-1, 4 Jan 2027
- Stopped Calcium 500 mg, 4 Jan 2027. Reason: course finished

*Answers to our questions*
Q: When is the next eye check due?
A: This month.

*What to do next*
- Meera: collect report, by 6 Jan 2027
- Rohan: book eye check, by 15 Jan 2027

*Next visit*
Mon 5 Apr 2027, 11:30 am, Dr Sudha Menon

Written by the family. Please follow the doctor's own prescription."""
    copied = owner.sql("SELECT specialty, place FROM visits ORDER BY id DESC LIMIT 1")[0]
    assert tuple(copied) == ("diabetes", "Lakeside Clinic")
    assert "Next brief started: 5 Apr, 0 questions." in owner.page(f"/visits/{visit}/wrap-up?saved=next")


def test_reopen_keeps_everything(owner, now):
    person, medicine, other, visit = setup(owner, now)
    owner.wrap(visit, "said", {"said": "Kept.", "seen": said_hash(None)})
    owner.ok(f"/visits/{visit}/delete", status=409)
    owner.ok(f"/visits/{visit}/reopen")
    owner.ok(f"/visits/{visit}/reopen", status=409)
    assert status(owner, visit) == "planned"
    assert owner.value("SELECT doctor_said FROM visits WHERE id=?", visit) == "Kept."


def test_wrapup_change_lines_show_fractions_and_whatsapp_keeps_decimals(owner, now):
    person = owner.add_person()
    med = owner.add_medicine(person, "Telmisartan", strength="5-160-12.5 mg", morning="0.5", start_date=now.day(-30))
    visit = owner.add_visit(person, now.day())
    owner.wrap(visit, "medicines", {
        "changed_any": "yes",
        **row(owner, med, "changed", strength="5-160-12.5 mg", morning="1"),
        "new-0-name": "Med 01-02-2027", "new-0-strength": "5-160-12.5 mg", "new-0-morning": "0.5",
    })
    page = owner.page(f"/visits/{visit}/wrap-up")
    changes_html = re.search(r'<ul class="changes">(.*?)</ul>', page, re.S)[1]
    plain_changes = re.sub("<[^>]+>", "", changes_html)
    assert "Telmisartan 5-160-12.5 mg: ½-0-0 to 1-0-0" in plain_changes
    assert "Med 01-02-2027 5-160-12.5 mg, ½-0-0" in plain_changes
    assert "0.5-0-0" not in plain_changes and "12½" not in plain_changes

    message = re.search(r'<textarea id="summary-text"[^>]*>(.*?)</textarea>', page, re.S)[1]
    assert "Telmisartan 5-160-12.5 mg: 0.5-0-0 to 1-0-0" in message
    assert "Med 01-02-2027 5-160-12.5 mg, 0.5-0-0" in message
    assert "½" not in message
