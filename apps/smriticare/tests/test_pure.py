"""Tables for the functions a wrong brief would come from."""
from datetime import date
from zoneinfo import ZoneInfo

import pytest

from smriticare.brief import compared, describe, kept, timeline, unanswered
from smriticare.calendar import build_event, escape, fold
from smriticare.doctors import name_key
from smriticare.files import sniff
from smriticare.fmt import day, dose, milli, time_of_day
from smriticare.forms import clean, parse_date, parse_milli
from smriticare.medicines import pattern_from_steps, pattern_units, rebased_stock, run_out, slots

MED = {"id": 1, "name": "Metformin", "purpose": "Sugar", "status": "current", "start_date": "2026-01-01"}


def event(number, kind, when=None, strength="500 mg", pattern="1-0-1", units=2000, visit=None, reason=None):
    return {"id": number, "medicine_id": 1, "kind": kind, "event_date": when, "strength": strength,
            "pattern": pattern, "units_milli": units, "visit_id": visit, "reason": reason}


def kinds(entries):
    return [e["kind"] for e in entries]


def test_timeline_change_keeps_old_and_new_values():
    entries = timeline([MED], [event(1, "started"), event(2, "changed", "2026-05-01", pattern="1-1-1", units=3000)])
    assert kinds(entries) == ["started", "changed"]
    assert entries[1]["frm"]["pattern"] == "1-0-1" and entries[1]["to"]["pattern"] == "1-1-1"


def test_timeline_correction_is_not_a_change_and_fixes_the_new_value():
    entries = timeline([MED], [event(1, "started"), event(2, "changed", "2026-05-01", strength="1000 mg"),
                               event(3, "corrected", "2026-05-02", strength="850 mg")])
    assert kinds(entries) == ["started", "changed"]
    assert entries[1]["to"]["strength"] == "850 mg" and entries[1]["frm"]["strength"] == "500 mg"


def test_timeline_drops_a_change_corrected_back_to_nothing():
    entries = timeline([MED], [event(1, "started"), event(2, "changed", "2026-05-01", strength="1000 mg"),
                               event(3, "corrected", "2026-05-02", strength="500 mg")])
    assert kinds(entries) == ["started"]


def test_timeline_undone_stop_disappears():
    events = [event(1, "started"), event(2, "stopped", "2026-05-01"), event(3, "stop_undone", "2026-05-02")]
    assert kinds(timeline([MED], events)) == ["started"]


def test_timeline_skips_medicines_entered_by_mistake():
    assert timeline([{**MED, "status": "void"}], [event(1, "started"), event(2, "voided", "2026-05-01")]) == []


def test_timeline_start_date_comes_from_the_medicine():
    entries = timeline([{**MED, "start_date": None}], [event(1, "started", "2026-02-02")])
    assert entries[0]["date"] is None


def visit(number, day_, doctor, time=None, reviewed=1):
    return {"id": number, "visit_date": day_, "visit_time": time, "doctor_id": doctor, "medicines_reviewed": reviewed}


DIABETES, KNEE, NEW = 1, 2, 3
DAY1 = visit(10, "2026-03-01", DIABETES)
DAY5 = visit(11, "2026-03-05", KNEE)


@pytest.mark.parametrize("doctor, entry_date, entry_visit, listed", [
    (DIABETES, "2026-03-01", 10, False),  # recorded in that doctor's own wrap-up
    (DIABETES, "2026-03-01", None, True),  # same day, on the medicine page
    (DIABETES, "2026-03-05", 11, True),
    (DIABETES, "2026-03-07", None, True),
    (DIABETES, "2026-02-28", None, False),
    (DIABETES, None, None, False),
    (NEW, "2026-03-05", 11, True),  # a new doctor has not seen the knee visit's changes
    (NEW, "2026-03-03", None, False),
])
def test_rule_table(doctor, entry_date, entry_visit, listed):
    since, basis = compared([DAY1, DAY5], doctor)
    entry = {"date": entry_date, "visit_id": entry_visit, "seq": 1, "kind": "started"}
    assert (kept([entry], since, basis) == [entry]) is listed
    assert basis == ("same_doctor" if doctor == DIABETES else "other_doctor")
    assert since == (DAY1 if doctor == DIABETES else DAY5)


def test_compared_with_nothing():
    assert compared([], DIABETES) == (None, "none")
    assert kept([{"date": "2026-01-01", "visit_id": None, "seq": 1}], None, "none") == []
    assert unanswered([], None) == []


def test_latest_visit_is_chosen_by_date_then_time():
    early, late = visit(2, "2026-03-05", DIABETES, "09:00"), visit(1, "2026-03-05", DIABETES, "17:00")
    assert compared([late, early], DIABETES)[0] == late


def test_unanswered_looks_at_any_doctor_from_the_compared_visit_on():
    older = visit(1, "2026-02-01", KNEE, reviewed=0)
    later = visit(2, "2026-03-05", KNEE, reviewed=0)
    assert unanswered([older, DAY1, later], DAY1) == [later]


def test_kept_is_newest_first():
    entries = [{"date": d, "visit_id": None, "seq": n} for n, d in enumerate(["2026-03-02", "2026-03-09"])]
    assert [e["date"] for e in kept(entries, DAY1, "same_doctor")] == ["2026-03-09", "2026-03-02"]


@pytest.mark.parametrize("frm, to, expected", [
    (("2.5 mg", "0-0-1", 1000), ("5 mg", "0-0-1", 1000), "Amlodipine 2.5 mg to 5 mg"),
    (("5 mg", "1-0-1", 2000), ("5 mg", "1-1-1", 3000), "Amlodipine 5 mg: 1-0-1 to 1-1-1"),
    (("5 mg", "1-0-0", 1000), ("10 mg", "0-0-1", 1000), "Amlodipine 5 mg, 1-0-0 to 10 mg, 0-0-1"),
    (("5 mg", "Weekly", 2000), ("5 mg", "Weekly", 3000), "Amlodipine 5 mg: Weekly (2 a day) to Weekly (3 a day)"),
    ((None, None, None), ("5 mg", None, None), "Amlodipine not recorded to 5 mg"),
])
def test_change_wording(frm, to, expected):
    keys = ("strength", "pattern", "units_milli")
    entry = {"kind": "changed", "name": "Amlodipine", "date": "2026-11-04", "reason": None, "purpose": None,
             "frm": dict(zip(keys, frm)), "to": dict(zip(keys, to))}
    assert describe(entry)["what"] == expected


@pytest.mark.parametrize("pattern, units", [
    ("1-0-1", 2000), ("0.5-0-0.5-0", 1000), ("1-1-1", 3000), ("If needed", None), ("1-0", None), (None, None)])
def test_pattern_units(pattern, units):
    assert pattern_units(pattern) == units


def test_pattern_with_four_decimals_is_refused():
    with pytest.raises(ValueError):
        pattern_units("0.0001-0-1")


def test_steps_and_slots():
    assert pattern_from_steps([1000, None, 500]) == "1-0-0.5"
    assert pattern_from_steps([None, None, None]) is None
    assert pattern_from_steps([0, 0, 0]) is None
    assert slots("1-0-0.5") == {"morning": "1", "afternoon": "0", "night": "0.5", "other": ""}
    assert slots("0.5-0-0.5-0")["other"] == "0.5-0-0.5-0"
    assert slots(None)["other"] == ""


def stocked(stock, units, status="current"):
    return {"status": status, "stock_milli": stock, "units_milli": units, "stock_date": "2027-01-04"}


@pytest.mark.parametrize("medicine, expected", [
    (stocked(20000, 2000), date(2027, 1, 14)),  # 20 tablets at 2 a day: 10 days
    (stocked(5000, 500), date(2027, 1, 14)),  # half tablets
    (stocked(1000, 2000), date(2027, 1, 4)),  # not one full day
    (stocked(0, 1000), date(2027, 1, 4)),
    (stocked(10_000_000, 1000), None),  # more than ten years
    (stocked(None, 1000), None),
    (stocked(1000, None), None),
    (stocked(1000, 1000, "stopped"), None),
])
def test_run_out(medicine, expected):
    assert run_out(medicine) == expected


def test_stock_rebased_when_units_change():
    assert rebased_stock(20000, "2027-01-01", 2000, "2027-01-04") == (14000, "2027-01-04")
    assert rebased_stock(2000, "2027-01-01", 2000, "2027-01-04") == (0, "2027-01-04")


@pytest.mark.parametrize("name, key", [
    ("Dr. Menon", "menon"), ("menon", "menon"), ("DOCTOR  Menon", "menon"), ("Sudha Menon", "sudha menon"),
    ("डॉ. मेनन", "मेनन"), ("Dr", "dr"), ("O'Brien", "o brien")])
def test_doctor_name_key(name, key):
    assert name_key(name) == key


def test_parsing():
    assert clean("  a\x00b\r\n c ") == "ab  c"
    assert clean("a\r\nb", multiline=True) == "a\nb"
    assert clean("   ") is None
    assert parse_date("2027-02-30") is None and parse_date("20270101") is None
    assert parse_date("1800-01-01") is None
    assert parse_milli("0.5") == 500 and parse_milli("2") == 2000 and parse_milli(".25") == 250
    assert parse_milli("1.2345") is None and parse_milli("-1") is None and parse_milli("1e3") is None
    assert milli(2500) == "2.5" and milli(10000) == "10" and milli(None) == ""
    assert time_of_day("00:05") == "12:05 am" and time_of_day("12:00") == "12:00 pm"
    assert day("2027-01-04", weekday=True) == "Mon 4 Jan 2027"
    assert dose({"pattern": None, "units_milli": None}) is None


def test_file_types_are_read_from_the_first_bytes():
    assert sniff(b"%PDF-1.7") == "application/pdf"
    assert sniff(b"\xff\xd8\xff\xe0") == "image/jpeg"
    assert sniff(b"\x89PNG\r\n\x1a\n") == "image/png"
    assert sniff(b"<html>") is None


def test_calendar_escaping_folding_and_time():
    assert escape("a,b;c\\d\ne") == "a\\,b\\;c\\\\d\\ne"
    folded = fold("SUMMARY:" + "स्वास्थ्य " * 30)
    assert all(len(line.encode()) <= 75 for line in folded.split("\r\n"))
    assert folded.replace("\r\n ", "") == "SUMMARY:" + "स्वास्थ्य " * 30
    timed = build_event(uid="visit-1@x", summary="Visit: Dr A", day="2027-01-04", time="02:30",
                        zone=ZoneInfo("Asia/Kolkata"), stamp=0, location="Clinic, 2nd floor")
    assert "DTSTART:20270103T210000Z\r\nDTEND:20270103T220000Z" in timed
    assert "LOCATION:Clinic\\, 2nd floor" in timed and "VALARM" not in timed
    whole = build_event(uid="followup-1@x", summary="Task", day="2027-12-31", time=None,
                        zone=ZoneInfo("Asia/Kolkata"), stamp=0)
    assert "DTSTART;VALUE=DATE:20271231\r\nDTEND;VALUE=DATE:20280101" in whole


def test_keep_doses_wraps_only_doses_and_escapes():
    from smriticare.fmt import keep_doses
    out = keep_doses("<b> 0-1-0 to 0-1-1 on 2026-12-26")
    assert out == ('&lt;b&gt; <span class="nowrap">0-1-0</span> to <span class="nowrap">0-1-1</span> on '
                   '<span class="nowrap">2026-12-26</span>')
    assert keep_doses("1½ tablets, 500 mg, 5-10 days") == "1½ tablets, 500 mg, 5-10 days"
    assert keep_doses("½-0-½-0 and 1½-0-1") == (
        '<span class="nowrap">½-0-½-0</span> and <span class="nowrap">1½-0-1</span>'
    )


@pytest.mark.parametrize("raw, expected", [
    ("0.25", "¼"),
    ("0.5", "½"),
    ("0.75", "¾"),
    ("1", "1"),
    ("1.5", "1½"),
    ("2.25", "2¼"),
    ("10", "10"),
    ("0.3", "0.3"),
    ("0", "0"),
    (None, ""),
    ("", ""),
    ("0.0", "0"),
    ("0.50", "½"),
    ("1.0", "1"),
    ("12.5", "12½"),
    ("0.125", "0.125"),
    ("0.249", "0.249"),
    ("1.255", "1.255"),
    (".5", "½"),
    ("If needed", "If needed"),
])
def test_fraction_display(raw, expected):
    from smriticare.fmt import fraction
    assert fraction(raw) == expected


def test_keep_doses_break_after_hyphen():
    from smriticare.fmt import keep_doses
    assert keep_doses("12.3-0.33-77.7", break_after_hyphen=True) == (
        '<span class="dose-parts"><span class="nowrap">12.3</span>-<wbr>'
        '<span class="nowrap">0.33</span>-<wbr><span class="nowrap">77.7</span></span>'
    )
    assert keep_doses("12½-22½-62½", break_after_hyphen=True) == (
        '<span class="dose-parts"><span class="nowrap">12½</span>-<wbr>'
        '<span class="nowrap">22½</span>-<wbr><span class="nowrap">62½</span></span>'
    )
    assert keep_doses("<b>0.5-0-0</b>", break_after_hyphen=True) == (
        '&lt;b&gt;<span class="nowrap">0.5-0-0</span>&lt;/b&gt;'
    )
    assert keep_doses("<b>12.3-0.33-77.7</b>", break_after_hyphen=True) == (
        '&lt;b&gt;<span class="dose-parts"><span class="nowrap">12.3</span>-<wbr>'
        '<span class="nowrap">0.33</span>-<wbr><span class="nowrap">77.7</span></span>&lt;/b&gt;'
    )


@pytest.mark.parametrize("values, expected", [
    ({"pattern": None, "units_milli": None}, "Dose not recorded"),
    ({}, "Dose not recorded"),
    ({"pattern": "0.5-0-1.5", "units_milli": 2000}, "½-0-1½"),
    ({"pattern": "0.25-0.75-2.25", "units_milli": 3250}, "¼-¾-2¼"),
    ({"pattern": "0.3-0-10", "units_milli": 10300}, "0.3-0-10"),
    ({"pattern": "0.5-0-0.3", "units_milli": 800}, "0.5-0-0.3"),
    ({"pattern": "0.5-0-0.5-0-0.5", "units_milli": None}, "½-0-½-0-½"),
    ({"pattern": "0.5-0-0.5-0-0.3", "units_milli": None}, "0.5-0-0.5-0-0.3"),
    ({"pattern": None, "units_milli": 500}, "½ a day, time not recorded"),
    ({"pattern": None, "units_milli": 300}, "0.3 a day, time not recorded"),
    ({"pattern": "If needed", "units_milli": None}, "If needed"),
    ({"pattern": "If needed", "units_milli": 500}, "If needed (½ a day)"),
])
def test_dose_display_and_missing_dose(values, expected):
    from smriticare.fmt import dose_display
    assert dose_display(values) == expected
    assert dose_display({"pattern": None, "units_milli": None}) not in ("0", "", "No dose")
    # Decimals stay untouched for forms, saved values and WhatsApp text.
    assert dose({"pattern": "0.5-0-1.5", "units_milli": 2000}) == "0.5-0-1.5"
    assert milli(500) == "0.5"


@pytest.mark.parametrize("raw, expected", [
    ("0.5-0-0.25", "½-0-¼"),
    ("1.5-0-1", "1½-0-1"),
    ("1-1-1-0.5", "1-1-1-½"),
    ("0.5-0-0.5-0-0.5", "½-0-½-0-½"),
    ("0.5-0.5", "½-½"),
    ("0.5-0-0.3", "0.5-0-0.3"),
    ("0.5-0-0.5-0-0.3", "0.5-0-0.5-0-0.3"),
    ("0.5-0.3", "0.5-0.3"),
    ("0.3-0-1", "0.3-0-1"),
    ("12.5-22.5-62.5", "12½-22½-62½"),
    ("12.3-0.33-77.7", "12.3-0.33-77.7"),
    ("5-160-12.5 mg", "5-160-12.5 mg"),
    ("If needed", "If needed"),
])
def test_pattern_display(raw, expected):
    from smriticare.fmt import pattern_display
    assert pattern_display(raw) == expected


def test_describe_fractions_only_converts_dose_and_keeps_ambiguous_raw():
    from smriticare import fmt
    assert not hasattr(fmt, "show_doses")
    entry = {
        "kind": "changed",
        "name": "Med 01-02-2027",
        "date": "2026-11-04",
        "reason": None,
        "purpose": None,
        "frm": {"strength": "5-160-12.5 mg", "pattern": "0.5-0-0", "units_milli": 500},
        "to": {"strength": "5-160-12.5 mg", "pattern": "1-0-0", "units_milli": 1000},
    }
    assert describe(entry, fractions=True)["what"] == "Med 01-02-2027 5-160-12.5 mg: ½-0-0 to 1-0-0"
    assert describe(entry, fractions=False)["what"] == "Med 01-02-2027 5-160-12.5 mg: 0.5-0-0 to 1-0-0"

    same = {
        "kind": "changed",
        "name": "Metformin",
        "date": "2026-11-04",
        "reason": None,
        "purpose": None,
        "frm": {"strength": "500 mg", "pattern": "0.50-0-1", "units_milli": 1500},
        "to": {"strength": "500 mg", "pattern": "0.5-0-1", "units_milli": 1500},
    }
    assert describe(same, fractions=True)["what"] == "Metformin 500 mg: 0.50-0-1 to 0.5-0-1"

    started = {
        "kind": "started",
        "name": "Med 01-02-2027",
        "date": "2026-11-04",
        "reason": None,
        "purpose": None,
        "frm": None,
        "to": {"strength": "5-160-12.5 mg", "pattern": "0.5-0-0.25", "units_milli": 750},
    }
    assert describe(started, fractions=True)["what"] == "Med 01-02-2027 5-160-12.5 mg, ½-0-¼"
    assert describe(started, fractions=False)["what"] == "Med 01-02-2027 5-160-12.5 mg, 0.5-0-0.25"

    stopped = {
        "kind": "stopped",
        "name": "Med 01-02-2027",
        "date": "2026-11-04",
        "reason": None,
        "purpose": None,
        "frm": {"strength": "5-160-12.5 mg", "pattern": "0.5-0-0", "units_milli": 500},
        "to": None,
    }
    assert describe(stopped, fractions=True)["what"] == "Med 01-02-2027 5-160-12.5 mg"


def test_history_what_same_display_shows_written_patterns():
    from smriticare.medicines import _history_what
    entry = {
        "kind": "changed",
        "name": "Metformin",
        "frm": {"strength": "500 mg", "pattern": "0.50-0-1", "units_milli": 1500},
        "to": {"strength": "500 mg", "pattern": "0.5-0-1", "units_milli": 1500},
    }
    assert _history_what(entry) == "Metformin 500 mg: 0.50-0-1 to 0.5-0-1"
