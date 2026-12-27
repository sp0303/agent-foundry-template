"""Medicines, their history and run-out dates (A5 and PRD item 2)."""
import re

import pytest

from conftest import text


def test_twenty_tablets_at_two_a_day(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, morning="1", night="1", stock="20")
    page = owner.page(f"/medicines/{medicine}")
    assert "Runs out 14 Jan 2027. Enough up to 13 Jan. This is an estimate from the stock on 4 Jan" in page
    assert "Buy soon: Metformin" not in owner.page("/")  # ten days away
    now.advance(days=2)
    assert "Buy soon: Metformin" not in owner.page("/")  # eight days away
    now.advance(days=1)
    home = owner.page("/")
    assert home.count("Buy soon: Metformin") == 1  # seven days
    assert home.count("Runs out 14 Jan. This is an estimate.") == 1  # seven days
    now.advance(days=20)
    home = owner.page("/")
    assert "Buy soon: Metformin" in home and "Runs out 14 Jan. This is an estimate." in home  # already past


def test_half_tablets_and_no_stock_left(owner, now):
    person = owner.add_person()
    half = owner.add_medicine(person, "Half", pattern="", other="0.5-0-0.5-0", stock="5")
    assert "Runs out 9 Jan 2027" in owner.page(f"/medicines/{half}")
    empty = owner.add_medicine(person, "Empty", morning="1", stock="0")
    assert "Runs out 4 Jan 2027" in owner.page(f"/medicines/{empty}")


def test_counting_again(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, morning="1")
    owner.edit(f"/medicines/{medicine}/stock", {"stock": "3"}, f"/medicines/{medicine}")
    assert "Runs out 7 Jan 2027" in owner.page(f"/medicines/{medicine}")
    owner.edit(f"/medicines/{medicine}/stock", {"stock": ""}, f"/medicines/{medicine}", status=400)
    owner.edit(f"/medicines/{medicine}/stock", {"stock": "3", "stock_date": now.day(1)}, f"/medicines/{medicine}", status=400)
    owner.stop(medicine, now.day())
    owner.ok(f"/medicines/{medicine}/stock", {"stock": "3"}, status=409)


def stock_of(owner, medicine):
    return tuple(owner.sql("SELECT stock_milli, stock_date FROM medicines WHERE id=?", medicine)[0])


def test_dose_change_rebases_stock_and_strength_change_clears_it(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, strength="500 mg", morning="1", night="1", stock="20",
                                  stock_date=now.day(-3))
    owner.change(medicine, now.day(), strength="500 mg", morning="1", afternoon="1", night="1")
    assert stock_of(owner, medicine) == (14000, now.day())
    owner.change(medicine, now.day(), strength="1000 mg", morning="1", night="1")
    assert stock_of(owner, medicine) == (None, None)


def test_a_correction_leaves_stock_alone(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, morning="1", stock="10")
    owner.ok(f"/medicines/{medicine}/correct", {"seen": owner.seen(medicine), "name": "Metformin", "morning": "2"})
    assert stock_of(owner, medicine) == (10000, now.day())


@pytest.mark.parametrize("fields, message", [
    ({"name": ""}, "Please fill this in."),
    ({"name": "x" * 121}, "This is too long"),
    ({"name": "a", "morning": "1", "units": "2"}, "The boxes add to 1 a day"),
    ({"name": "a", "morning": "1", "other": "If needed"}, "either the boxes or Other"),
    ({"name": "a", "other": "0-0-0"}, "add to between"),
    ({"name": "a", "units": "101"}, "Enter a number from 0.01 to 100"),
    ({"name": "a", "units": "0.0001"}, "Enter a number"),
    ({"name": "a", "stock": "10001"}, "Enter a number from 0 to 10000"),
    ({"name": "a", "start_date": "2027-01-05"}, "cannot be in the future")])
def test_add_validation(owner, fields, message):
    person = owner.add_person()
    response = owner.ok(f"/people/{person}/medicines/new", {"form_key": "0" * 32, **fields}, status=400)
    assert message in text(response)
    assert owner.value("SELECT COUNT(*) FROM medicines") == 0


def test_pattern_fills_units_and_double_tap_adds_once(owner):
    person = owner.add_person()
    data = {"name": "Metformin", "other": "1-0-1", "form_key": "a" * 32}
    owner.ok(f"/people/{person}/medicines/new", data)
    owner.ok(f"/people/{person}/medicines/new", data)
    assert [tuple(r) for r in owner.sql("SELECT pattern, units_milli FROM medicines")] == [("1-0-1", 2000)]


def test_save_and_add_another(owner):
    person = owner.add_person()
    response = owner.ok(f"/people/{person}/medicines/new", {"name": "A", "again": "1", "form_key": "b" * 32})
    assert response.headers["Location"].endswith("/medicines/new")


def test_change_rules(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, strength="500 mg", morning="1", start_date=now.day(-10))

    def change(date, strength="850 mg", status=400, seen=None):
        return text(owner.ok(f"/medicines/{medicine}/change", {
            "seen": seen or owner.seen(medicine), "date": date, "strength": strength, "morning": "1"}, status=status))

    assert "Change the strength or the dose." in change(now.day(), "500 mg")
    assert "cannot be in the future" in change(now.day(1))
    assert "cannot be before 25 Dec 2026" in change(now.day(-11))
    first = owner.seen(medicine)
    change(now.day(-2), status=303)
    assert "cannot be before 2 Jan 2027" in change(now.day(-3), "1 g")
    stale = change(now.day(), "1 g", status=409, seen=first)
    assert "changed Metformin after you opened this page" in stale and "850 mg" in stale
    assert owner.value("SELECT strength FROM medicines") == "850 mg"


def test_changed_by_becomes_the_prescriber(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, morning="1", prescriber="Dr A")
    owner.change(medicine, now.day(), night="1", changed_by="Dr B")
    assert owner.value("SELECT prescriber FROM medicines") == "Dr B"


def test_stop_undo_void_and_start_again(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, strength="1 mg", morning="1")
    old = owner.seen(medicine)
    owner.stop(medicine, now.day(), "sugar low")
    assert "Stopped (1)" in owner.page(f"/people/{person}/medicines")
    owner.ok(f"/medicines/{medicine}/stop", {"seen": old, "date": now.day()}, status=409)
    assert 'value="1 mg"' in owner.page(f"/people/{person}/medicines/new?from={medicine}")
    owner.ok(f"/medicines/{medicine}/undo-stop")
    owner.ok(f"/medicines/{medicine}/undo-stop", status=409)
    owner.ok(f"/medicines/{medicine}/void")
    owner.ok(f"/medicines/{medicine}/correct", {"seen": owner.seen(medicine), "name": "x"}, status=409)
    page = owner.page(f"/people/{person}/medicines")
    assert "Entered by mistake (1)" in page and "Taking now" not in page
    history = owner.page(f"/medicines/{medicine}")
    for line in ("Started", "Stopped", "Stop undone", "Entered by mistake"):
        assert line in history
    assert owner.value("SELECT COUNT(*) FROM medicine_events") == 4  # nothing is ever removed


def test_corrected_start_date_cannot_pass_a_later_change(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, morning="1", start_date=now.day(-20))
    owner.change(medicine, now.day(-10), night="1")
    response = owner.ok(f"/medicines/{medicine}/correct", {
        "seen": owner.seen(medicine), "name": "Metformin", "night": "1", "start_date": now.day(-5)}, status=400)
    assert "cannot be after 25 Dec 2026" in text(response)


@pytest.mark.parametrize("action", ["change", "stop", "correct"])
def test_action_pages(owner, action):
    person = owner.add_person()
    medicine = owner.add_medicine(person, strength="500 mg", morning="1", night="1")
    page = owner.page(f"/medicines/{medicine}/{action}")
    assert 'name="seen"' in page and "500 mg" in page


def test_changed_since_shows_old_and_new_strength(owner, now):
    person = owner.add_person()
    amlo = owner.add_medicine(person, "Amlodipine", strength="2.5 mg", morning="1", start_date=now.day(-30))
    glime = owner.add_medicine(person, "Glimepiride", strength="1 mg", morning="1", start_date=now.day(-30))
    visit = owner.add_visit(person, now.day(-10), doctor="Dr Menon")
    owner.wrap(visit, "medicines", {"changed_any": "no"})
    owner.change(amlo, now.day(-2), strength="5 mg", morning="1", reason="BP high", changed_by="Dr Rao")
    owner.stop(glime, now.day(-1), "Sugar low")
    owner.add_medicine(person, "Vitamin B12", strength="1500 mcg", morning="0.5", start_date=now.day(-1))

    page = owner.page(f"/people/{person}/medicines")
    assert "Changed since 25 Dec 2026" in page
    section = re.search(r'<section class="slip" aria-labelledby="changed">(.*?)</section>', page, re.S)[1]
    assert 'class="was-now"' in section
    assert "2.5 mg" in section and "5 mg" in section
    assert "BP high" in section and "Dr Rao" in section
    changes = re.search(r'<ul class="changes">(.*?)</ul>', section, re.S)[1]
    assert "Stopped" in changes and "Glimepiride 1 mg" in changes and "Sugar low" in changes
    assert "Started" in changes and "Vitamin B12 1500 mcg" in changes
    assert "\u00bd-0-0" in changes and "0.5-0-0" not in changes
    assert "Stopped 3 Jan 2027" in page


def test_changed_since_with_strength_and_dose_change(owner, now):
    person = owner.add_person()
    med = owner.add_medicine(person, "Amlodipine", strength="2.5 mg", morning="0.5", start_date=now.day(-30))
    visit = owner.add_visit(person, now.day(-10), doctor="Dr Menon")
    owner.wrap(visit, "medicines", {"changed_any": "no"})
    owner.change(med, now.day(-2), strength="5 mg", morning="1", reason="BP high")

    page = owner.page(f"/people/{person}/medicines")
    section = re.search(r'<section class="slip" aria-labelledby="changed">(.*?)</section>', page, re.S)[1]
    assert "2.5 mg" in section and "5 mg" in section
    assert "\u00bd-0-0" in section and "1-0-0" in section


def test_changed_since_missing_dose_says_not_recorded(owner, now):
    person = owner.add_person()
    med = owner.add_medicine(person, "Amlodipine", strength="2.5 mg", start_date=now.day(-30))
    visit = owner.add_visit(person, now.day(-10), doctor="Dr Menon")
    owner.wrap(visit, "medicines", {"changed_any": "no"})
    owner.change(med, now.day(-2), strength="5 mg", morning="1")

    page = owner.page(f"/people/{person}/medicines")
    section = re.search(r'<section class="slip" aria-labelledby="changed">(.*?)</section>', page, re.S)[1]
    assert "2.5 mg" in section and "5 mg" in section
    assert "Dose not recorded" in section and "1-0-0" in section
    assert "no dose" not in section.lower()


def test_medicines_single_list_buy_soon_first_and_missing_dose(owner, now):
    person = owner.add_person()
    owner.add_medicine(person, "Alpha", strength="50 mg")
    owner.add_medicine(person, "Zeta", strength="10 mg", morning="1", stock="3")

    page = owner.page(f"/people/{person}/medicines")
    assert "Taking now, 2" in page
    assert page.index("Zeta") < page.index("Alpha")
    assert "Buy soon" in page and "an estimate" in page
    alpha_row = re.search(r'<a class="row med-row"[^>]*>(?:(?!</a>).)*Alpha.*?</a>', page, re.S)[0]
    assert "Dose not recorded" in alpha_row
    assert "no dose" not in alpha_row.lower()


def test_action_page_shows_big_strip_and_missing_dose(owner):
    person = owner.add_person()
    dosed = owner.add_medicine(person, "Metformin", strength="500 mg", morning="0.5", night="1")
    page = owner.page(f"/medicines/{dosed}/change")
    assert "strip-big" in page and "\u00bd" in page and "No dose" in page

    missing = owner.add_medicine(person, "Tramadol", strength="50 mg")
    page = owner.page(f"/medicines/{missing}/change")
    assert "Dose not recorded" in page and "No dose" not in page


def test_history_and_list_show_fractions_and_preserve_strength_and_name(owner, now):
    person = owner.add_person()
    med = owner.add_medicine(person, "Telmisartan", strength="5-160-12.5 mg", morning="0.5", start_date=now.day(-30))
    visit = owner.add_visit(person, now.day(-10), doctor="Dr Menon")
    owner.wrap(visit, "medicines", {"changed_any": "no"})
    owner.change(med, now.day(-2), strength="5-160-12.5 mg", morning="1")
    named = owner.add_medicine(person, "Med 01-02-2027", strength="5-160-12.5 mg", morning="0.5", start_date=now.day(-1))

    list_page = owner.page(f"/people/{person}/medicines")
    changes = re.search(r'<ul class="changes">(.*?)</ul>', list_page, re.S)[1]
    plain_changes = re.sub("<[^>]+>", "", changes)
    assert "Telmisartan 5-160-12.5 mg: ½-0-0 to 1-0-0" in plain_changes
    assert "Med 01-02-2027 5-160-12.5 mg, ½-0-0" in plain_changes
    assert "0.5-0-0" not in plain_changes and "12½" not in plain_changes

    history_page = owner.page(f"/medicines/{med}")
    history = re.search(r'<section class="slip" aria-labelledby="history">(.*?)</section>', history_page, re.S)[1]
    plain_history = re.sub("<[^>]+>", "", history)
    assert "Telmisartan 5-160-12.5 mg: ½-0-0 to 1-0-0" in plain_history
    assert "Telmisartan 5-160-12.5 mg, ½-0-0" in plain_history
    assert "0.5-0-0" not in plain_history and "12½" not in plain_history

    named_page = owner.page(f"/medicines/{named}")
    named_history = re.search(r'<section class="slip" aria-labelledby="history">(.*?)</section>', named_page, re.S)[1]
    plain_named = re.sub("<[^>]+>", "", named_history)
    assert "Med 01-02-2027 5-160-12.5 mg, ½-0-0" in plain_named
    assert "0.5-0-0" not in plain_named and "12½" not in plain_named


def test_small_strip_switches_to_written_for_long_decimals_big_does_not(owner):
    person = owner.add_person()
    med = owner.add_medicine(person, "ExactDose", strength="10 mg",
                             morning="12.3", afternoon="0.33", night="77.7")

    list_page = owner.page(f"/people/{person}/medicines")
    row_html = re.search(r'<a class="row med-row"[^>]*>(?:(?!</a>).)*ExactDose.*?</a>', list_page, re.S)[0]
    assert 'class="strip' not in row_html
    assert 'class="dose"' in row_html
    assert "12.3-0.33-77.7" in re.sub("<[^>]+>", "", row_html)

    med_page = owner.page(f"/medicines/{med}")
    assert 'class="strip strip-big"' in med_page
    for part in ("12.3", "0.33", "77.7"):
        assert part in med_page

    change_page = owner.page(f"/medicines/{med}/change")
    assert 'class="strip strip-big"' in change_page
    for part in ("12.3", "0.33", "77.7"):
        assert part in change_page
