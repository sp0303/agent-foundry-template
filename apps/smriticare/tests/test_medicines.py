"""Medicines, their history and run-out dates (A5 and PRD item 2)."""
import pytest

from conftest import text


def test_twenty_tablets_at_two_a_day(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, morning="1", night="1", stock="20")
    page = owner.page(f"/medicines/{medicine}")
    assert "Runs out 14 Jan 2027. Enough up to 13 Jan. This is an estimate from the stock on 4 Jan" in page
    assert "Metformin runs out" not in owner.page("/")  # ten days away
    now.advance(days=2)
    assert "Metformin runs out" not in owner.page("/")  # eight days away
    now.advance(days=1)
    assert owner.page("/").count("Metformin runs out 14 Jan.") == 1  # seven days
    now.advance(days=20)
    assert "Metformin runs out 14 Jan." in owner.page("/")  # already past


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
