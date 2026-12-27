"""Findings of the QA review. Each test states what a doctor or a relative must see."""
import html
import io
import re

import pytest

from conftest import JPG, PDF, Browser, text
from smriticare.fmt import day
from smriticare.wrapup import said_hash
from test_brief import changes_on, whatsapp


def brief(owner, person, when, doctor="Dr Menon"):
    return owner.page(f"/visits/{owner.add_visit(person, when, doctor=doctor)}/brief")


def unchanged(owner, visit):
    owner.wrap(visit, "medicines", {"changed_any": "no"})


def choose(owner, medicine, action, **fields):
    data = {f"med-{medicine}-action": action, f"med-{medicine}-seen": owner.seen(medicine)}
    data.update({f"med-{medicine}-{key}": value for key, value in fields.items()})
    return data


@pytest.fixture
def family(owner):
    other = Browser(owner.app)
    other.join(owner.invite(), "rohan")
    return owner, other


# --- 1. a correction is not a change -----------------------------------------

def correct(owner, medicine, **fields):
    row = owner.sql("SELECT * FROM medicines WHERE id=?", medicine)[0]
    data = {"seen": owner.seen(medicine), "name": row["name"], "strength": row["strength"] or "",
            "start_date": row["start_date"] or ""}
    pattern = row["pattern"] or ""
    if re.fullmatch(r"[0-9.]+-[0-9.]+-[0-9.]+", pattern):
        data.update(zip(("morning", "afternoon", "night"), pattern.split("-")))
    else:
        data["other"] = pattern
        data["units"] = f"{row['units_milli'] / 1000:g}" if row["units_milli"] else ""
    data.update(fields)
    owner.ok(f"/medicines/{medicine}/correct", data)


@pytest.mark.parametrize("when", ["before", "between", "after"])
def test_correcting_the_strength_never_shows_as_a_change(owner, now, when):
    person = owner.add_person()
    wrong, right = "50 mg", "500 mg"
    medicine = owner.add_medicine(person, "Metformin", strength=wrong, morning="1", night="1",
                                  start_date="2025-01-01")
    unchanged(owner, owner.add_visit(person, now.day(-10), doctor="Dr Menon"))
    if when == "before":
        correct(owner, medicine, strength=right)
        wrong = right
    owner.change(medicine, now.day(-5), strength=wrong, morning="1")
    if when == "between":
        correct(owner, medicine, strength=right)
        wrong = right
    owner.change(medicine, now.day(-3), strength=wrong, morning="1", night="2")
    if when == "after":
        correct(owner, medicine, strength=right)
    changes = changes_on(brief(owner, person, now.day(1)))
    assert len(changes) == 2, changes
    assert all(" 50 mg" not in c for c in changes), changes
    assert "1-0-0 to 1-0-2" in changes[0] and "1-0-1 to 1-0-0" in changes[1]


def test_the_reported_case_and_history_keeps_the_original(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, "Metformin", strength="50 mg", morning="1", night="1",
                                  start_date="2025-01-01")
    unchanged(owner, owner.add_visit(person, now.day(-10), doctor="Dr Menon"))
    owner.change(medicine, now.day(-5), strength="50 mg", morning="1")
    correct(owner, medicine, strength="500 mg")
    changes = changes_on(brief(owner, person, now.day(1)))
    assert len(changes) == 1 and "Metformin 500 mg: 1-0-1 to 1-0-0" in changes[0], changes
    history = re.sub("<[^>]+>", "", owner.page(f"/medicines/{medicine}"))
    assert "50 mg, 1-0-1" in history


def test_correcting_name_pattern_and_units(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, "Metfornin", strength="5 mg", other="with lunch", units="1",
                                  start_date="2025-01-01")
    unchanged(owner, owner.add_visit(person, now.day(-10), doctor="Dr Menon"))
    owner.change(medicine, now.day(-5), strength="10 mg", other="with lunch", units="1")
    correct(owner, medicine, name="Metformin", other="after food", units="2")
    changes = changes_on(brief(owner, person, now.day(1)))
    assert len(changes) == 1 and "Metformin 5 mg to 10 mg" in changes[0], changes


def test_correcting_back_a_wrong_change_removes_it(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, strength="5 mg", morning="1", start_date="2025-01-01")
    unchanged(owner, owner.add_visit(person, now.day(-10), doctor="Dr Menon"))
    owner.change(medicine, now.day(-5), strength="50 mg", morning="1")
    correct(owner, medicine, strength="5 mg")
    assert changes_on(brief(owner, person, now.day(1))) == []


# --- 2. the text copy drops nothing -------------------------------------------

def test_text_copy_keeps_every_character(owner, now):
    person = owner.add_person()
    owner.add_medicine(person, "Drug_A", strength="2*500 mg", other="1~2 tablets `if` pain")
    visit = owner.add_visit(person, now.day())
    copy = whatsapp(owner.page(f"/visits/{visit}/brief"))
    for expected in ("Drug\u02cdA", "2\u2217500 mg", "1\u223c2 tablets \u02cbif\u02cb pain"):
        assert expected in copy, (expected, copy)
    owner.wrap(visit, "said", {"said": "take 2*5 ~ daily", "seen": said_hash(None)})
    assert "take 2\u22175 \u223c daily" in owner.page(f"/visits/{visit}")


# --- 3 and 7. no silent overwrites --------------------------------------------

def person_form(**changes):
    return {"name": "Savitri", "birth_year": "", "sex": "", "blood_group": "", "allergies": "",
            "conditions": "", "emergency_name": "", "emergency_phone": "", **changes}


def conflict(first, second, path, mine, theirs, form_page=None, expect=()):
    """Both open the form; `second` saves; `first` must be told and nothing saved.
    Returns the page as sent."""
    form_page = form_page or path
    opened = first.base(form_page, path)
    second.edit(path, theirs, form_page)
    response = first.ok(path, {"base": opened, **mine}, status=409)
    for words in ("Rohan", "Nothing was saved", *expect):
        assert words in text(response), (words, text(response))
    return response.get_data(as_text=True)


def resubmit(browser, page, path, data):
    base = re.findall(r'name="base" value="([^"]*)"', page)[0]
    return browser.ok(path, {"base": html.unescape(base), **data})


def test_person_conflict_keeps_both_peoples_work(family):
    owner, other = family
    person = owner.add_person()
    path = f"/people/{person}/edit"
    page = conflict(owner, other, path, person_form(emergency_phone="98"),
                    person_form(allergies="Penicillin"), expect=("Penicillin",))
    assert owner.value("SELECT emergency_phone FROM persons") is None
    assert 'value="98"' in page
    # what was not touched now shows their value, so saving cannot wipe it
    assert re.search(r'id="f-allergies"[^>]*>Penicillin</textarea>', page)
    resubmit(owner, page, path, person_form(allergies="Penicillin", emergency_phone="98"))
    assert tuple(owner.sql("SELECT allergies, emergency_phone FROM persons")[0]) == ("Penicillin", "98")


def test_a_form_without_its_version_is_not_saved(owner):
    person = owner.add_person()
    owner.ok(f"/people/{person}/edit", person_form(allergies="x"), status=409)
    assert owner.value("SELECT allergies FROM persons") is None


def test_saving_the_same_form_twice_is_not_a_conflict(owner):
    person = owner.add_person()
    path = f"/people/{person}/edit"
    opened = owner.base(path)
    for _ in range(2):
        owner.ok(path, {"base": opened, **person_form(allergies="sulfa")})


def test_visit_report_question_follow_up_and_doctor_conflicts(family, now):
    owner, other = family
    person = owner.add_person()
    visit = owner.add_visit(person, now.day(2))
    doctor = str(owner.value("SELECT doctor_id FROM visits"))
    base = {"doctor": doctor, "visit_date": now.day(2)}
    conflict(owner, other, f"/visits/{visit}/edit", {**base, "place": "X"},
             {**base, "tell_doctor": "Fainted twice"}, expect=("Fainted twice",))
    assert owner.value("SELECT tell_doctor FROM visits") == "Fainted twice"
    assert owner.value("SELECT place FROM visits") is None

    owner.upload(person)
    report = owner.value("SELECT id FROM reports")
    details = {"title": "Mine", "report_date": "2027-01-01", "kind": "blood"}
    conflict(owner, other, f"/reports/{report}/edit", details, {**details, "title": "Theirs"},
             expect=("Theirs",))
    assert owner.value("SELECT title FROM reports") == "Theirs"

    question = owner.add_question(person)
    conflict(owner, other, f"/questions/{question}/edit", {"edit_text": "Mine?"},
             {"edit_text": "Theirs?"}, f"/people/{person}/questions", expect=("Theirs?",))
    assert owner.value("SELECT text FROM questions") == "Theirs?"

    follow_up = owner.add_follow_up(person, "Book", now.day())
    task = {"task": "Mine", "owner_name": "Meera", "due_date": now.day()}
    conflict(owner, other, f"/follow-ups/{follow_up}/edit", task, {**task, "task": "Theirs"},
             expect=("Theirs",))
    assert owner.value("SELECT task FROM follow_ups") == "Theirs"

    conflict(owner, other, f"/doctors/{doctor}/edit", {"name": "Dr Mine"}, {"name": "Dr Theirs"},
             expect=("Dr Theirs",))
    assert owner.value("SELECT name FROM doctors") == "Dr Theirs"


def test_stock_count_conflict(family, now):
    owner, other = family
    medicine = owner.add_medicine(owner.add_person(), morning="1", stock="10")
    conflict(owner, other, f"/medicines/{medicine}/stock", {"stock": "7", "stock_date": now.day()},
             {"stock": "30", "stock_date": now.day()}, f"/medicines/{medicine}")
    assert owner.value("SELECT stock_milli FROM medicines") == 30000


def test_medicine_conflict_keeps_what_was_typed(family, now):
    owner, other = family
    person = owner.add_person()
    medicine = owner.add_medicine(person, morning="1")
    seen, path = owner.seen(medicine), f"/medicines/{medicine}/change"
    opened = owner.base(path)
    other.change(medicine, now.day(), night="2")
    page = text(owner.ok(path, {"base": opened, "seen": seen, "date": now.day(), "morning": "1",
                                "afternoon": "0", "night": "0", "reason": "my typed reason"}, status=409))
    assert "Rohan" in page and "0-0-2" in page and 'value="my typed reason"' in page
    assert re.search(r'name="night"[^>]*value="2"', page)  # untouched dose shows theirs
    assert owner.value("SELECT pattern FROM medicines") == "0-0-2"


def test_a_second_answer_is_never_discarded_as_saved(family, now):
    owner, other = family
    person = owner.add_person()
    question = owner.add_question(person, "Eye?")
    visit = owner.add_visit(person, now.day())
    owner.wrap(visit, "answers", {f"answer-{question}": "March"})
    owner.wrap(visit, "answers", {f"answer-{question}": "March"})  # the same words: nothing to decide
    page = text(other.wrap(visit, "answers", {f"answer-{question}": "After the sugar test"}, status=409))
    assert "March" in page and "After the sugar test" in page and "Meera" in page
    assert owner.value("SELECT answer FROM questions") == "March"
    seen = re.search(rf'name="replace-{question}" value="([0-9a-f]+)"', page)[1]
    other.wrap(visit, "answers", {f"answer-{question}": "After the sugar test", f"replace-{question}": seen})
    assert owner.value("SELECT answer FROM questions") == "After the sugar test"


# --- 4. a corrected visit date takes its medicine changes with it --------------

def test_moving_a_visit_moves_its_medicine_events(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, "Amlo", strength="5 mg", morning="1", start_date="2025-01-01")
    knee = owner.add_visit(person, now.day(-20), doctor="Dr Knee")
    owner.wrap(knee, "medicines", {"changed_any": "yes", **choose(owner, medicine, "stopped"),
                                   "new-0-name": "Calcium", "new-0-night": "1"})
    unchanged(owner, owner.add_visit(person, now.day(-10), doctor="Dr Menon"))
    doctor = str(owner.value("SELECT doctor_id FROM visits WHERE id=?", knee))
    assert "move with it" in owner.page(f"/visits/{knee}/edit")
    owner.edit(f"/visits/{knee}/edit", {"doctor": doctor, "visit_date": now.day(-3)})
    assert {r[0] for r in owner.sql("SELECT event_date FROM medicine_events WHERE visit_id=?", knee)} == {now.day(-3)}
    assert owner.value("SELECT start_date FROM medicines WHERE name='Calcium'") == now.day(-3)
    changes = " ".join(changes_on(brief(owner, person, now.day(1))))
    assert "Amlo" in changes and "Calcium" in changes


# --- 5 and 12. doctors ---------------------------------------------------------

def test_a_typed_doctor_name_is_never_ignored(owner, now):
    person = owner.add_person()
    visit = owner.add_visit(person, now.day(1), doctor="Dr Menon")
    doctor = str(owner.value("SELECT doctor_id FROM visits"))
    for path, editing in ((f"/visits/{visit}/edit", True), (f"/people/{person}/visits/new", False)):
        data = {"doctor": doctor, "doctor_name": "Dr Rao", "visit_date": now.day(1), "form_key": "a" * 32}
        if editing:
            data["base"] = owner.base(path)
        page = text(owner.ok(path, data, status=400))
        assert "Someone new" in page and 'value="Dr Rao"' in page
    assert owner.value("SELECT COUNT(*) FROM doctors") == 1


def test_two_doctors_with_one_name_are_never_merged_silently(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, "Aspirin", start_date="2025-01-01")
    heart = owner.add_visit(person, now.day(-5), doctor="Dr Sharma", specialty="heart")
    owner.wrap(heart, "medicines", {"changed_any": "yes", **choose(owner, medicine, "stopped")})
    path = f"/people/{person}/visits/new"
    data = {"doctor": "new", "doctor_name": "Dr. Sharma", "specialty": "dentist", "visit_date": now.day(1),
            "form_key": "b" * 32}
    page = text(owner.ok(path, data, status=409))
    assert "Same doctor?" in page and "Yes: Dr Sharma (heart)" in page
    assert owner.value("SELECT COUNT(*) FROM visits") == 1
    visit = owner.ok(path, {**data, "same_doctor": "different"}).headers["Location"]
    assert owner.value("SELECT COUNT(*) FROM doctors") == 2
    assert "First visit to Dr. Sharma" in owner.page(visit + "/brief")
    listing = owner.page("/doctors")
    assert "heart" in listing and "dentist" in listing
    options = owner.page(path)
    assert "Dr Sharma (heart)" in options and "Dr. Sharma (dentist)" in options
    third = {**data, "specialty": "", "form_key": "c" * 32, "visit_date": now.day(2)}
    owner.ok(path, third, status=409)  # typing the name again must ask which one
    heart_id = owner.value("SELECT doctor_id FROM visits WHERE id=?", heart)
    owner.ok(path, {**third, "same_doctor": str(heart_id)})
    assert owner.value("SELECT COUNT(*) FROM doctors") == 2
    second = owner.value("SELECT MAX(id) FROM doctors")
    owner.edit(f"/doctors/{second}/edit", {"name": "Dr. Sharma"})  # keeps its own name


# --- 6. units per day -----------------------------------------------------------

def test_units_are_shown_when_the_pattern_does_not_say(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, "Lasix", strength="40 mg", other="after breakfast", units="0.5",
                                  start_date="2025-01-01")
    unchanged(owner, owner.add_visit(person, now.day(-10), doctor="Dr Menon"))
    page = brief(owner, person, now.day(1))
    assert "after breakfast (0.5 a day)" in page and "after breakfast (0.5 a day)" in whatsapp(page)
    owner.change(medicine, now.day(-1), strength="20 mg", other="after breakfast", units="2")
    changed = brief(owner, person, now.day(1))
    change = changes_on(changed)[0]
    for words in ("40 mg", "20 mg", "\u00bd a day", "2 a day"):
        assert words in change, change
    assert "0.5 a day" in whatsapp(changed)


# --- 8. run-out after a change ---------------------------------------------------

def test_as_needed_use_counts_as_nothing_before_a_change(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, other="If needed", stock="20", start_date=now.day(-50))
    now.advance(days=10)
    owner.change(medicine, now.day(), morning="1", night="1")
    page = owner.page(f"/medicines/{medicine}")
    assert f"Runs out {day(now.day(10))}." in page and "estimate" in page


# --- 9. the same medicine twice ----------------------------------------------------

def test_adding_a_medicine_already_on_the_list_asks_first(owner, now):
    person = owner.add_person()
    owner.add_medicine(person, "Warfarin", strength="2 mg")
    path = f"/people/{person}/medicines/new"
    data = {"name": " warfarin. ", "form_key": "d" * 32}
    page = text(owner.ok(path, data, status=409))
    assert "Already on the list. Same medicine?" in page and 'name="dup"' in page
    owner.ok(path, {**data, "dup": "1"})
    owner.ok(path, {**data, "dup": "1"})
    assert owner.value("SELECT COUNT(*) FROM medicines") == 2


def test_wrapup_and_first_steps_ask_too(family, now):
    owner, other = family
    person = owner.add_person()
    visit = owner.add_visit(person, now.day())
    row = {"changed_any": "yes", "new-0-name": "Warfarin", "new-0-night": "1"}
    key = {"form_key": "e" * 32}
    owner.wrap(visit, "medicines", {**row, **key})
    owner.wrap(visit, "medicines", {**row, **key})  # a double tap is not a duplicate
    page = text(other.wrap(visit, "medicines", row, status=409))
    assert "Already on the list" in page and 'name="new-0-dup"' in page
    other.wrap(visit, "medicines", {**row, "new-0-dup": "1"})
    assert owner.value("SELECT COUNT(*) FROM medicines") == 2
    second = owner.add_person("B")
    steps = f"/start/{second}/medicines"
    both = {"med-0-name": "Ecosprin", "med-1-name": "ECOSPRIN", "form_key": "f" * 32}
    assert 'name="med-1-dup"' in text(owner.ok(steps, both, status=409))
    owner.ok(steps, {**both, "med-1-dup": "1"})


# --- 10 and 11. the wrap-up keeps what was given ----------------------------------

def test_camera_photo_and_file_are_both_kept(owner, now):
    visit = owner.add_visit(owner.add_person(), now.day())

    def both(second):
        return {"photo": (io.BytesIO(JPG), "a.jpg"), "file": (io.BytesIO(second), "b.pdf")}

    owner.wrap(visit, "photo", both(PDF), content_type="multipart/form-data")
    assert owner.value("SELECT COUNT(*) FROM reports") == 2
    owner.wrap(visit, "photo", both(b"nonsense"), status=400, content_type="multipart/form-data")
    assert owner.value("SELECT COUNT(*) FROM reports") == 2


def test_rows_four_and_later_keep_typed_values(owner, now):
    person = owner.add_person()
    visit = owner.add_visit(person, now.day())
    response = owner.wrap(visit, "medicines", {"changed_any": "yes", "new-4-strength": "500 mg"}, status=400)
    page = " ".join(text(response).split())
    assert re.search(r'name="new-4-strength"[^>]*value="500 mg"', page)
    assert '<details class="repeat" data-row open>' in page
    response = owner.wrap(visit, "follow-ups", {"fu-5-due": now.day(3)}, status=400)
    assert f'value="{now.day(3)}"' in text(response)
    second = owner.add_person("B")
    response = owner.ok(f"/start/{second}/medicines", {"med-5-morning": "1", "form_key": "2" * 32}, status=400)
    assert 'name="med-5-morning"' in text(response)


# --- the mutations that survived -------------------------------------------------

def test_another_persons_visit_is_not_the_last_visit(owner, now):
    person, other = owner.add_person(), owner.add_person("Other")
    unchanged(owner, owner.add_visit(other, now.day(-1), doctor="Dr Menon"))
    assert "no earlier visit" in brief(owner, person, now.day(1))


def test_late_wrapup_dates_changes_by_the_visit_and_links_new_medicines(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, "Old", morning="1", start_date="2025-01-01")
    visit = owner.add_visit(person, now.day())
    visit_day = now.day()
    now.advance(days=4)
    owner.wrap(visit, "medicines", {"changed_any": "yes", **choose(owner, medicine, "stopped"),
                                    "new-0-name": "Fresh", "new-0-night": "1"})
    rows = owner.sql("SELECT kind, event_date, visit_id FROM medicine_events WHERE id>(SELECT MIN(id) FROM medicine_events) ORDER BY id")
    assert [tuple(r) for r in rows] == [("stopped", visit_day, visit), ("started", visit_day, visit)]


def test_other_doctors_are_compared_by_date_not_entry_order(owner, now):
    person = owner.add_person()
    later = owner.add_visit(person, now.day(-2), doctor="Dr Late")
    earlier = owner.add_visit(person, now.day(-20), doctor="Dr Early")
    unchanged(owner, later)
    unchanged(owner, earlier)
    page = brief(owner, person, now.day(1), "Dr Zed")
    assert "Dr Late" in page and "Dr Early" not in page


def test_the_compared_visit_without_medicine_answer_warns(owner, now):
    person = owner.add_person()
    visit = owner.add_visit(person, now.day(-5), doctor="Dr Menon")
    owner.wrap(visit, "said", {"said": "x", "seen": said_hash(None)})
    assert 'class="caution"' in brief(owner, person, now.day(1))


def test_reopening_keeps_the_medicine_answer(owner, now):
    person = owner.add_person()
    visit = owner.add_visit(person, now.day(-5))
    unchanged(owner, visit)
    owner.ok(f"/visits/{visit}/reopen")
    assert owner.value("SELECT medicines_reviewed FROM visits") == 1


# --- dose entry is compact, and an empty column is not printed ----------------------

def test_other_dose_sits_behind_a_disclosure_everywhere_doses_are_entered(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, other="If needed")
    plain = owner.add_medicine(person, "Amlo", morning="1")
    visit = owner.add_visit(person, now.day())
    second = owner.add_person("B")
    pages = (f"/people/{person}/medicines/new", f"/medicines/{plain}/change", f"/medicines/{plain}/correct",
             f"/visits/{visit}/wrap-up", f"/start/{second}/medicines")
    for path in pages:
        page = owner.page(path)
        assert "Not a daily pattern?" in page, path
        for block in re.findall(r"<div data-dose.*?</details>", page, re.S):
            assert re.search(r"<details class=\"more\"[^>]*>.*name=\"[a-z0-9-]*other\"", block, re.S), path
    assert '<details class="more">' in owner.page(f"/medicines/{plain}/change")
    assert '<details class="more" open>' in owner.page(f"/medicines/{medicine}/change")
    page = text(owner.ok(f"/people/{person}/medicines/new", {"name": "X", "morning": "1", "other": "daily"},
                         status=400))
    assert '<details class="more" open>' in page


def test_the_for_column_is_left_out_when_every_row_is_empty(owner, now):
    person = owner.add_person()
    owner.add_medicine(person, "Amlo")
    visit = owner.add_visit(person, now.day(1))
    path = f"/visits/{visit}/brief"
    header = '<th scope="col" class="by">Prescribed by</th>'
    assert header not in owner.page(path)
    owner.add_medicine(person, "Telma", purpose="Pressure")
    page = owner.page(path)
    assert "Pressure" in page
    assert header not in page
    owner.add_medicine(person, "Metformin", prescriber="Dr Menon")
    page = owner.page(path)
    assert header in page
    assert "Dr Menon" in page


# --- a dose typed on a row not marked "Changed" is never dropped -------------------

def wrap_setup(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, "Amlodipine", strength="5 mg", morning="1", start_date="2025-01-01")
    return medicine, owner.add_visit(person, now.day())


def typed(owner, medicine, action, changed_any="yes", **fields):
    shown = {"strength": "5 mg", "morning": "1", "afternoon": "0", "night": "0", "other": "", "units": ""}
    return {"changed_any": changed_any, **choose(owner, medicine, action, **{**shown, **fields})}


def asks(response):
    page = " ".join(text(response).split())
    assert "You typed a new dose for Amlodipine. Did the doctor change it?" in page
    return page


@pytest.mark.parametrize("action, changed_any", [("same", "yes"), ("same", "no"), ("stopped", "yes")])
@pytest.mark.parametrize("fields", [{"night": "1"}, {"strength": "10 mg"}, {"morning": ""}])
def test_a_typed_dose_without_changed_is_asked_about(owner, now, action, changed_any, fields):
    medicine, visit = wrap_setup(owner, now)
    data = typed(owner, medicine, action, changed_any, **fields)
    page = asks(owner.wrap(visit, "medicines", data, status=400))
    assert owner.value("SELECT COUNT(*) FROM medicine_events") == 1
    assert owner.value("SELECT medicines_reviewed FROM visits") == 0
    for name, value in fields.items():  # kept as typed
        assert re.search(rf'name="med-{medicine}-{name}" type="text"[^>]*value="{value}"', page), name
    # neither choice is made for them, and the rows can be seen without JavaScript
    assert not re.search(rf'name="med-{medicine}-action" value="\w+" checked', page)
    assert 'class="repeat med-choice asked"' in page and "asking" in page


def answer(page, medicine, data, action, **changes):
    hidden = {name: re.search(rf'name="med-{medicine}-{name}" value="([^"]*)"', page)[1] for name in ("asked", "base")}
    return {**data, **{f"med-{medicine}-{k}": html.unescape(v) for k, v in hidden.items()},
            f"med-{medicine}-action": action, **{f"med-{medicine}-{k}": v for k, v in changes.items()}}


def test_answering_changed_saves_the_typed_dose(owner, now):
    medicine, visit = wrap_setup(owner, now)
    data = typed(owner, medicine, "same", night="1")
    page = owner.wrap(visit, "medicines", data, status=400).get_data(as_text=True)
    owner.wrap(visit, "medicines", answer(page, medicine, data, "changed"))
    assert owner.value("SELECT pattern FROM medicines") == "1-0-1"


def test_answering_same_again_saves_and_keeps_the_dose(owner, now):
    medicine, visit = wrap_setup(owner, now)
    data = typed(owner, medicine, "same", "no", night="1")
    page = owner.wrap(visit, "medicines", data, status=400).get_data(as_text=True)
    owner.wrap(visit, "medicines", answer(page, medicine, data, "same"))
    assert owner.value("SELECT pattern FROM medicines") == "1-0-0"
    assert owner.value("SELECT medicines_reviewed FROM visits") == 1


def test_a_value_typed_after_the_question_is_asked_about_again(owner, now):
    medicine, visit = wrap_setup(owner, now)
    data = typed(owner, medicine, "same", "no", night="1")
    page = owner.wrap(visit, "medicines", data, status=400).get_data(as_text=True)
    asks(owner.wrap(visit, "medicines", answer(page, medicine, data, "same", night="2"), status=400))


def test_untouched_rows_are_not_asked_about(owner, now):
    medicine, visit = wrap_setup(owner, now)
    data = typed(owner, medicine, "same", "no", units="1")  # JavaScript fills units from the boxes
    owner.wrap(visit, "medicines", data)


def test_a_row_left_alone_while_someone_else_changed_it_is_not_asked_about(owner, now):
    medicine, visit = wrap_setup(owner, now)
    base = re.search(rf'name="med-{medicine}-base" value="([^"]*)"', owner.get(f"/visits/{visit}/wrap-up").get_data(as_text=True))[1]
    data = typed(owner, medicine, "same", "no")
    owner.change(medicine, now.day(), strength="5 mg", night="1")
    owner.wrap(visit, "medicines", {**data, f"med-{medicine}-base": html.unescape(base)})


def test_no_changes_with_a_new_row_typed_saves_nothing(owner, now):
    medicine, visit = wrap_setup(owner, now)
    for row in ({"new-0-name": "Telma"}, {"new-3-night": "1"}):
        page = text(owner.wrap(visit, "medicines", {"changed_any": "no", **row}, status=400))
        assert "You chose No changes" in page and "asking" in page
    assert owner.value("SELECT COUNT(*) FROM medicine_events") == 1
