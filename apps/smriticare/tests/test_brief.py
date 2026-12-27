"""The brief, from the pages a family would actually use (A3, A4, rule table)."""
import re

from conftest import text


def changes_on(page):
    block = re.search(r'<ul class="changes">(.*?)</ul>', page, re.S)
    if not block:
        return []
    return [" ".join(re.sub("<[^>]+>", " ", item).split()) for item in re.findall(r"<li>(.*?)</li>", block[1], re.S)]


def whatsapp(page):
    return re.search(r'<textarea id="wa"[^>]*>(.*?)</textarea>', page, re.S)[1]


def done(owner, visit, **medicines):
    owner.wrap(visit, "medicines", medicines or {"changed_any": "no"})


def scenario(owner, now):
    """Three current medicines, one stopped and one changed since the last visit."""
    person = owner.add_person(allergies="", birth_year="1959")
    kept = owner.add_medicine(person, "Metformin", strength="500 mg", morning="1", night="1", start_date="2025-01-01")
    changed = owner.add_medicine(person, "Amlodipine", strength="2.5 mg", night="1", start_date="2025-01-01")
    stopped = owner.add_medicine(person, "Glimepiride", strength="1 mg", morning="1", start_date="2025-01-01")
    third = owner.add_medicine(person, "Telmisartan", strength="40 mg", morning="1", start_date="2025-01-01")
    done(owner, owner.add_visit(person, now.day(-30)))
    owner.change(changed, now.day(-10), strength="5 mg", night="1", reason="BP was high at home")
    owner.stop(stopped, now.day(-5), "sugar went low twice")
    brief = owner.add_visit(person, now.day(3))
    return person, brief, (kept, changed, stopped, third)


def test_exactly_the_two_changes_with_dates(owner, now):
    person, visit, (kept, changed, stopped, third) = scenario(owner, now)
    page = owner.page(f"/visits/{visit}/brief")
    assert changes_on(page) == [
        "Stopped Glimepiride 1 mg 30 Dec 2026. Reason: sugar went low twice",
        "Changed Amlodipine 2.5 mg to 5 mg 25 Dec 2026. Reason: BP was high at home",
    ]
    assert "Last visit: 5 Dec 2026, Dr Sudha Menon" in page
    assert "Taking now: 3 medicines" in page
    table = page[page.index("<tbody>"):page.index("</tbody>")]
    assert "5 mg" in table and "2.5 mg" not in table and "Glimepiride" not in table
    message = whatsapp(page)
    assert "- Stopped Glimepiride 1 mg, 30 Dec 2026" in message
    assert "- Changed Amlodipine 2.5 mg to 5 mg, 25 Dec 2026" in message
    assert message.count("\n- ") == 2
    assert "*Allergies: Not recorded*" in message and "None" not in message
    assert "About 68 (born 1959)" in message


def test_correction_and_void_and_undone_stop_are_not_changes(owner, now):
    person, visit, (kept, changed, stopped, third) = scenario(owner, now)
    owner.ok(f"/medicines/{stopped}/undo-stop")
    owner.ok(f"/medicines/{changed}/correct", {"seen": owner.seen(changed), "name": "Amlodipine", "strength": "10 mg",
                                               "night": "1"})
    owner.ok(f"/medicines/{kept}/correct", {"seen": owner.seen(kept), "name": "Metformin", "strength": "850 mg",
                                            "morning": "1", "night": "1", "start_date": "2025-01-01"})
    wrong = owner.add_medicine(person, "Wrongly typed", start_date=now.day(-1))
    owner.ok(f"/medicines/{wrong}/void")
    page = owner.page(f"/visits/{visit}/brief")
    assert changes_on(page) == ["Changed Amlodipine 2.5 mg to 10 mg 25 Dec 2026. Reason: BP was high at home"]
    assert "Wrongly typed" not in page


def test_first_ever_visit_says_so(owner, now):
    person = owner.add_person()
    owner.add_medicine(person, start_date=now.day(-1))
    page = owner.page(f"/visits/{owner.add_visit(person, now.day(1))}/brief")
    assert "This is the first visit recorded. There is no earlier visit to compare with." in page
    assert "No medicine changes" not in page and not changes_on(page)


def test_no_changes_and_first_visit_to_this_doctor_read_differently(owner, now):
    person = owner.add_person()
    done(owner, owner.add_visit(person, now.day(-20)))
    same = owner.page(f"/visits/{owner.add_visit(person, now.day(1))}/brief")
    assert "No medicine changes recorded since 15 Dec 2026." in same and "first visit" not in same
    other = owner.page(f"/visits/{owner.add_visit(person, now.day(2), doctor='Dr Rao')}/brief")
    assert "First visit to Dr Rao. Changes since your visit to Dr Sudha Menon on 15 Dec 2026." in other


def test_rule_table_through_the_app(owner, now):
    person = owner.add_person()
    names = {name: owner.add_medicine(person, name, strength="1 mg", morning="1", start_date="2025-01-01")
             for name in ("InDayOne", "DayOnePage", "InDayFive")}
    day1 = owner.add_visit(person, now.day(-8))
    day5 = owner.add_visit(person, now.day(-4), doctor="Dr Knee")

    def row(medicine):
        return {f"med-{medicine}-action": "stopped", f"med-{medicine}-seen": owner.seen(medicine)}

    done(owner, day1, changed_any="yes", **row(names["InDayOne"]))
    owner.stop(names["DayOnePage"], now.day(-8))
    done(owner, day5, changed_any="yes", **row(names["InDayFive"]))
    owner.add_medicine(person, "DayZero", start_date=now.day(-9))
    owner.add_medicine(person, "NoDate")

    diabetes = owner.add_visit(person, now.day())
    listed = " ".join(changes_on(owner.page(f"/visits/{diabetes}/brief")))
    assert "DayOnePage" in listed and "InDayFive" in listed
    for absent in ("InDayOne", "DayZero", "NoDate"):
        assert absent not in listed

    new = owner.page(f"/visits/{owner.add_visit(person, now.day(), doctor='Dr New')}/brief")
    listed = " ".join(changes_on(new))
    assert "InDayFive" in listed and "DayOnePage" not in listed
    assert "Changes since your visit to Dr Knee" in new


def test_unanswered_medicine_changes_warn_in_page_and_text(owner, now):
    person = owner.add_person()
    done(owner, owner.add_visit(person, now.day(-8)))
    later = owner.add_visit(person, now.day(-4), doctor="Dr Knee")
    owner.wrap(later, "said", {"said": "Rest the knee.", "seen": _hash("")})
    page = owner.page(f"/visits/{owner.add_visit(person, now.day())}/brief")
    warning = "Medicine changes from the 31 Dec 2026 visit have not been added. This list may be out of date."
    assert warning in page and warning in whatsapp(page)
    assert page.index(warning) < page.index("Last visit:")

    second = owner.add_visit(person, now.day(-2), doctor="Dr Eye")
    owner.wrap(second, "said", {"said": "Fine.", "seen": _hash("")})
    page = owner.page(f"/visits/{owner.add_visit(person, now.day(1))}/brief")
    assert "from the 31 Dec 2026 and 2 Jan 2027 visits" in page


def _hash(value):
    from smriticare.wrapup import said_hash
    return said_hash(value)


def test_brief_holds_everything_asked_for_and_nothing_is_cut(owner, now):
    person = owner.add_person(name="Savitri *K*", allergies="sulfa_drugs", conditions="diabetes", sex="female",
                              blood_group="B+", birth_year="1959", emergency_phone="99999")
    for number in range(30):
        owner.add_medicine(person, f"Med{number:02d}")
    questions = [owner.add_question(person, f"Question {n} ~here~") for n in range(12)]
    owner.upload(person, title="Sugar `test`")
    report = owner.value("SELECT id FROM reports")
    visit = owner.add_visit(person, now.day(1), visit_time="11:30", place="Lakeside", specialty="diabetes",
                            reason="review", tell_doctor="Feet swollen.\nShaky twice.")
    owner.edit(f"/visits/{visit}/reports", {"report": str(report)}, f"/visits/{visit}")
    page = owner.page(f"/visits/{visit}/brief")
    for expected in ("Med29", "Question 11", "Feet swollen.", "Sugar `test`", "B+", "female", "Lakeside",
                     "11:30 am", "not a prescription or medical advice".capitalize()[:5], "Lakeside"):
        assert expected in page
    assert "99999" not in page
    assert page.index("Question 0") < page.index("Question 11")
    message = whatsapp(page)
    # the reader's characters stay, as look-alikes WhatsApp does not format
    assert "*Savitri \u2217K\u2217*" in message and "sulfa\u02cddrugs" in message
    assert "Sugar \u02cbtest\u02cb" in message and "Question 3 \u223chere\u223c" in message
    assert "wa.me" not in page
    assert len(questions) == 12


def test_completed_visit_has_no_brief(owner, now):
    person = owner.add_person()
    visit = owner.add_visit(person, now.day(-1))
    done(owner, visit)
    response = owner.get(f"/visits/{visit}/brief")
    assert response.status_code == 303 and response.headers["Location"] == f"/visits/{visit}"


def test_dates_follow_the_indian_day(owner, now):
    now.set(2027, 1, 5, 0, 10)  # still 4 January in UTC
    person = owner.add_person()
    medicine = owner.add_medicine(person, stock="20", morning="1", night="1")
    assert owner.value("SELECT stock_date FROM medicines WHERE id=?", medicine) == "2027-01-05"


def test_sample_brief_is_public_and_marked(anon, now):
    page = anon.page("/sample?code=CARD-1")
    assert "Example, not a real person" in page and "Savitri Kulkarni" in page
    assert "/signup?code=CARD-1" in page
    assert anon.value("SELECT COUNT(*) FROM persons") == 0
    assert "Changed Amlodipine 2.5 mg to 5 mg" in text(anon.get("/sample"))
    assert "/signup?code=CARD-1" in anon.page("/welcome?code=CARD-1")


def _plain_changes(page):
    block = re.search(r'<ul class="changes">(.*?)</ul>', page, re.S)
    assert block
    return [" ".join(re.sub("<[^>]+>", "", item).split()) for item in re.findall(r"<li>(.*?)</li>", block[1], re.S)]


def test_change_lines_show_fractions_whatsapp_keeps_decimals_and_strength_unchanged(owner, now):
    person = owner.add_person()
    combo = owner.add_medicine(person, "Telmisartan", strength="5-160-12.5 mg", morning="0.5", start_date=now.day(-30))
    done(owner, owner.add_visit(person, now.day(-10)))
    owner.change(combo, now.day(-2), strength="5-160-12.5 mg", morning="1")
    owner.add_medicine(person, "Med 01-02-2027", strength="5-160-12.5 mg", morning="0.5", start_date=now.day(-1))
    visit = owner.add_visit(person, now.day(2))

    brief_page = owner.page(f"/visits/{visit}/brief")
    brief_changes = " | ".join(_plain_changes(brief_page))
    assert "Telmisartan 5-160-12.5 mg: ½-0-0 to 1-0-0" in brief_changes
    assert "Med 01-02-2027 5-160-12.5 mg, ½-0-0" in brief_changes
    assert "0.5-0-0" not in brief_changes
    assert "12½" not in brief_changes

    message = whatsapp(brief_page)
    assert "Telmisartan 5-160-12.5 mg: 0.5-0-0 to 1-0-0" in message
    assert "Med 01-02-2027 5-160-12.5 mg, 0.5-0-0" in message
    assert "½" not in message

    home_page = owner.page("/")
    home_changes = " | ".join(_plain_changes(home_page))
    assert "Telmisartan 5-160-12.5 mg: ½-0-0 to 1-0-0" in home_changes
    assert "Med 01-02-2027 5-160-12.5 mg, ½-0-0" in home_changes
    assert "0.5-0-0" not in home_changes
    assert "12½" not in home_changes
