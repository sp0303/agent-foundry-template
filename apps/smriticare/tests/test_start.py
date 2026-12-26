""""I have a visit soon" (A17)."""
import re

from conftest import Browser, text


def test_sign_up_to_brief_through_the_steps_only(owner, now):
    assert "Is a doctor's visit coming up?" in owner.page("/start")
    person_form = {"name": "Savitri", "adult": "1", "consent_basis": "patient_agreed", "form_key": "1" * 32}
    first = owner.ok("/start/person", person_form)
    assert owner.ok("/start/person", person_form).headers["Location"] == first.headers["Location"]
    visit_url = first.headers["Location"]
    person = int(re.search(r"/start/(\d+)/visit", visit_url)[1])

    assert "Finish your brief" in owner.page("/")
    assert f'href="{visit_url}"' in owner.page("/")
    visit_form = {"doctor_name": "Dr Menon", "visit_date": now.day(2), "visit_time": "11:30", "form_key": "2" * 32}
    medicines_url = owner.ok(visit_url, visit_form).headers["Location"]
    assert owner.ok(visit_url, visit_form).headers["Location"] == medicines_url
    assert f'href="{medicines_url}"' in owner.page("/")

    medicine_form = {"med-0-name": "Metformin", "med-0-morning": "1", "med-0-night": "1", "med-1-name": "Calcium",
                     "med-2-name": "", "form_key": "3" * 32}
    question_url = owner.ok(medicines_url, medicine_form).headers["Location"]
    assert owner.ok(medicines_url, medicine_form).headers["Location"] == question_url

    brief_url = owner.ok(question_url, {"text": "Why swelling?", "form_key": "4" * 32}).headers["Location"]
    assert owner.ok(question_url, {"text": "Why swelling?", "form_key": "4" * 32}).headers["Location"] == brief_url
    brief = owner.page(brief_url)
    for expected in ("Your first brief is ready.", "Savitri", "For Dr Menon", "Metformin", "1-0-1", "Calcium",
                     "Why swelling?", "Not recorded"):
        assert expected in brief
    for table, count in (("persons", 1), ("visits", 1), ("medicines", 2), ("questions", 1)):
        assert owner.value(f"SELECT COUNT(*) FROM {table}") == count
    assert owner.value("SELECT start_date FROM medicines LIMIT 1") is None

    assert owner.get("/start").headers["Location"] == "/"
    assert owner.get(f"/start/{person}/question").headers["Location"] == "/"
    assert "Finish your brief" not in owner.page("/")


def test_steps_can_be_skipped(owner, now):
    visit_url = owner.ok("/start/person", {"name": "S", "adult": "1", "consent_basis": "patient_agreed",
                                           "form_key": "5" * 32}).headers["Location"]
    medicines = owner.ok(visit_url, {"doctor_name": "Dr A", "visit_date": now.day(),
                                     "form_key": "6" * 32}).headers["Location"]
    response = owner.ok(medicines, {"form_key": "7" * 32}, status=400)
    assert "choose Skip for now" in text(response)
    question = owner.ok(medicines, {"skip": "1"}).headers["Location"]
    brief = owner.ok(question, {"text": "", "form_key": "8" * 32}).headers["Location"]
    assert "No medicines recorded" in owner.page(brief)


def test_missing_confirmation_and_past_date_are_refused(owner, now):
    response = owner.ok("/start/person", {"name": "S", "consent_basis": "patient_agreed", "form_key": "9" * 32},
                        status=400)
    assert "only for adults" in text(response)
    response = owner.ok("/start/person", {"name": "S", "adult": "1", "form_key": "9" * 32}, status=400)
    assert "Please ask them first" in text(response)
    assert owner.value("SELECT COUNT(*) FROM persons") == 0
    person = owner.add_person()
    response = owner.ok(f"/start/{person}/visit", {"doctor_name": "Dr A", "visit_date": now.day(-1),
                                                   "form_key": "a" * 32}, status=400)
    assert "too early" in text(response)


def test_all_steps_render(owner):
    person = owner.add_person()
    for path in ("visit", "medicines", "question"):
        assert "Step" in owner.page(f"/start/{person}/{path}")
    assert owner.get("/start/person").headers["Location"] == f"/start/{person}/visit"
