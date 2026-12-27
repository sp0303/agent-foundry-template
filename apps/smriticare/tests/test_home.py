"""Home data (slice 4): chosen person, other people's attention, medicines folding and changes."""
import pytest
from flask import template_rendered

from conftest import Browser, text
from smriticare.home import PERSON_COOKIE, home_dose_cells, short_names, split_medicines


def home_ctx(browser, path="/"):
    captured = {}

    def record(sender, template, context, **extra):
        if template.name == "home.html":
            captured.update(context)

    template_rendered.connect(record, browser.app)
    try:
        response = browser.get(path)
    finally:
        template_rendered.disconnect(record, browser.app)
    return response, captured


def add_medicines(owner, person, count, **fields):
    ids = []
    for index in range(1, count + 1):
        ids.append(owner.add_medicine(person, f"Med {index:02d}", morning="1", start_date="2025-01-01", **fields))
    return ids


def complete_visit(owner, person, visit_date, doctor="Dr Sudha Menon"):
    visit = owner.add_visit(person, visit_date, doctor=doctor)
    owner.wrap(visit, "medicines", {"changed_any": "no"})
    return visit


@pytest.mark.parametrize("total, expected_shown, expected_hidden", [
    (0, 0, 0),
    (8, 8, 0),
    (10, 10, 0),
    (11, 8, 3),
    (15, 8, 7),
    (25, 8, 17),
])
def test_medicine_folding_counts(owner, total, expected_shown, expected_hidden):
    person = owner.add_person("Savitri Kulkarni")
    add_medicines(owner, person, total)
    response, ctx = home_ctx(owner)
    assert response.status_code == 200
    assert len(ctx["home_medicines"]) == total
    assert len(ctx["home_shown"]) == expected_shown
    assert len(ctx["home_hidden"]) == expected_hidden
    # List order preserved across shown and hidden.
    assert [m["name"] for m in ctx["home_shown"]] == sorted(m["name"] for m in ctx["home_shown"])
    assert [m["name"] for m in ctx["home_hidden"]] == sorted(m["name"] for m in ctx["home_hidden"])
    assert {m["id"] for m in ctx["home_shown"]}.isdisjoint({m["id"] for m in ctx["home_hidden"]})
    assert len(ctx["home_shown"]) + len(ctx["home_hidden"]) == total


def test_nine_changed_medicines_are_all_shown(owner, now):
    person = owner.add_person("Savitri Kulkarni")
    meds = add_medicines(owner, person, 15, strength="5 mg")
    visit = complete_visit(owner, person, now.day(-30))
    # Change the last 9 medicines (all beyond index 5) so none would be shown by position alone.
    changed_ids = set(meds[6:])
    for med_id in meds[6:]:
        owner.change(med_id, now.day(-5), strength="10 mg", morning="1", reason="sugar review")
    response, ctx = home_ctx(owner)
    assert response.status_code == 200
    assert ctx["last_visit"]["id"] == visit
    assert ctx["since_visit"]["id"] == visit
    assert ctx["since_basis"] == "same_doctor"
    assert len(ctx["since_changes"]) == 9
    assert len(ctx["home_shown"]) == 9
    assert len(ctx["home_hidden"]) == 6
    assert {m["id"] for m in ctx["home_shown"]} == changed_ids
    assert all(m["tag"] == "changed" and m["pinned"] for m in ctx["home_shown"])
    assert [m["name"] for m in ctx["home_shown"]] == sorted(m["name"] for m in ctx["home_shown"])


def test_nine_total_changed_medicines_all_shown(owner, now):
    person = owner.add_person("Savitri Kulkarni")
    meds = add_medicines(owner, person, 9, strength="5 mg")
    complete_visit(owner, person, now.day(-30))
    for med_id in meds:
        owner.change(med_id, now.day(-5), strength="10 mg", morning="1")
    response, ctx = home_ctx(owner)
    assert response.status_code == 200
    assert len(ctx["home_shown"]) == 9
    assert len(ctx["home_hidden"]) == 0
    assert all(m["tag"] == "changed" for m in ctx["home_shown"])


def test_started_and_missing_dose_medicines_are_never_hidden(owner, now):
    person = owner.add_person("Savitri Kulkarni")
    add_medicines(owner, person, 12)
    complete_visit(owner, person, now.day(-20))
    started = owner.add_medicine(person, "Zzz New", morning="1", start_date=now.day(-2))
    missing = owner.add_medicine(person, "Zzz No Dose", start_date="2025-01-01")
    response, ctx = home_ctx(owner)
    assert response.status_code == 200
    assert len(ctx["home_medicines"]) == 14
    assert len(ctx["home_shown"]) == 8
    assert len(ctx["home_hidden"]) == 6
    shown_ids = {m["id"] for m in ctx["home_shown"]}
    assert started in shown_ids and missing in shown_ids
    shown_names = [m["name"] for m in ctx["home_shown"]]
    assert shown_names == sorted(shown_names, key=str.casefold)


def test_missing_dose_and_raw_dose_values(owner):
    person = owner.add_person("Savitri Kulkarni")
    owner.add_medicine(person, "A Missing")
    owner.add_medicine(person, "B Fraction", morning="0.5", afternoon="0", night="1")
    owner.add_medicine(person, "C Quarter", morning="0.25", afternoon="0.75", night="1.5")
    owner.add_medicine(person, "D Long Box", morning="10.25", afternoon="0", night="0")
    owner.add_medicine(person, "E Other", other="If needed")
    owner.add_medicine(person, "F Units Only", units="2")
    owner.add_medicine(person, "G Four Chars", morning="12.5", afternoon="0", night="0")

    response, ctx = home_ctx(owner)
    assert response.status_code == 200
    by_name = {m["name"]: m for m in ctx["home_medicines"]}

    missing = by_name["A Missing"]
    assert missing["dose_cells"] is None
    assert missing["dose"] is None
    assert missing["dose_missing"] is True
    assert missing["pinned"] is True
    assert all("no dose" not in str(v).lower() for v in missing.values())

    # Raw dose values are passed unchanged (fraction display belongs in fmt.py).
    assert by_name["B Fraction"]["dose_cells"] == ["0.5", "0", "1"]
    assert by_name["B Fraction"]["dose"] == "0.5-0-1"
    assert by_name["B Fraction"]["dose_missing"] is False

    assert by_name["C Quarter"]["dose_cells"] == ["0.25", "0.75", "1.5"]
    assert by_name["C Quarter"]["dose"] == "0.25-0.75-1.5"

    assert by_name["G Four Chars"]["dose_cells"] == ["12.5", "0", "0"]
    assert by_name["G Four Chars"]["dose"] == "12.5-0-0"

    # More than 4 chars in any box: no cells, full raw pattern kept intact.
    assert by_name["D Long Box"]["dose_cells"] is None
    assert by_name["D Long Box"]["dose"] == "10.25-0-0"
    assert by_name["D Long Box"]["dose_missing"] is False

    assert by_name["E Other"]["dose_cells"] is None
    assert by_name["E Other"]["dose"] == "If needed"
    assert by_name["E Other"]["dose_missing"] is False

    assert by_name["F Units Only"]["dose_cells"] is None
    assert by_name["F Units Only"]["dose"] == "2 a day, time not recorded"
    assert by_name["F Units Only"]["dose_missing"] is False


def test_changes_follow_next_brief_or_last_completed_visit(owner, now):
    person = owner.add_person("Savitri Kulkarni")
    kept_med = owner.add_medicine(person, "Metformin", strength="500 mg", morning="1", start_date="2025-01-01")
    stopped_med = owner.add_medicine(person, "Glimepiride", strength="1 mg", morning="1", start_date="2025-01-01")
    menon_visit = complete_visit(owner, person, now.day(-30), doctor="Dr Sudha Menon")
    owner.change(kept_med, now.day(-20), strength="850 mg", morning="1", reason="sugar high")
    rao_visit = complete_visit(owner, person, now.day(-10), doctor="Dr Leena Rao")
    owner.stop(stopped_med, now.day(-5), reason="low sugar")

    # No next visit: compares against latest completed visit (Dr Rao).
    _, ctx_no_next = home_ctx(owner)
    assert ctx_no_next["last_visit"]["id"] == rao_visit
    assert ctx_no_next["since_visit"]["id"] == rao_visit
    assert len(ctx_no_next["since_changes"]) == 1
    assert ctx_no_next["since_changes"][0]["kind"] == "stopped"
    assert "Glimepiride" in ctx_no_next["since_changes"][0]["what"]

    # With next visit to Dr Menon: follows brief.build_brief (compares against Dr Menon).
    owner.add_visit(person, now.day(3), doctor="Dr Sudha Menon")
    _, ctx_with_next = home_ctx(owner)
    assert ctx_with_next["last_visit"]["id"] == rao_visit
    assert ctx_with_next["since_visit"]["id"] == menon_visit
    assert ctx_with_next["since_basis"] == "same_doctor"
    assert len(ctx_with_next["since_changes"]) == 2
    assert {c["kind"] for c in ctx_with_next["since_changes"]} == {"changed", "stopped"}
    med_by_id = {m["id"]: m for m in ctx_with_next["home_medicines"]}
    assert med_by_id[kept_med]["tag"] == "changed"
    assert stopped_med not in med_by_id


def test_two_people_with_overdue_items_each_named(owner, now):
    savitri = owner.add_person("Savitri Kulkarni")
    ramesh = owner.add_person("रमेश Kulkarni")
    owner.add_visit(savitri, now.day(2), doctor="Dr Sudha Menon")
    owner.add_follow_up(savitri, "Book eye check", due=now.day(-2), who="Rohan")
    owner.add_follow_up(ramesh, "Show sugar report", due=now.day(-3), who="Meera")

    response, ctx = home_ctx(owner)
    assert response.status_code == 200
    assert ctx["chosen"]["id"] == savitri
    assert ctx["chosen_name"] == "Savitri"
    assert len(ctx["other_people"]) == 1
    other = ctx["other_people"][0]
    assert other["person"]["id"] == ramesh
    assert other["label"] == "रमेश"
    assert other["overdue_count"] == 1
    assert other["oldest_overdue"] == now.day(-3)
    assert other["overdue_follow_ups"][0]["task"] == "Show sugar report"
    assert ctx["others_overdue_total"] == 1


def test_five_people_with_overdue_waiting_and_soon_visits(owner, now):
    savitri = owner.add_person("Savitri Kulkarni")
    ramesh = owner.add_person("रमेश Kulkarni")
    kamala = owner.add_person("Kamala Iyer")
    vasant = owner.add_person("Vasant Kulkarni")
    nalini = owner.add_person("Nalini Rao")

    # Savitri has nearest visit -> chosen by default.
    owner.add_visit(savitri, now.day(2), doctor="Dr Menon")
    owner.add_follow_up(ramesh, "Sugar report", due=now.day(-5), who="Meera")
    owner.add_follow_up(ramesh, "BP log", due=now.day(-2), who="Meera")
    owner.add_follow_up(kamala, "Kidney scan", due=now.day(-4), who="Rohan")
    owner.add_follow_up(vasant, "Thyroid test", due=now.day(-3), who="Meera")
    owner.add_visit(vasant, now.day(-1), doctor="Dr Rao")  # wrap-up waiting
    owner.add_follow_up(nalini, "Eye check", due=now.day(-1), who="Rohan")
    owner.add_visit(nalini, now.day(1), doctor="Dr Joshi")  # visit tomorrow

    # Explicitly select Savitri so all 4 others are in other_people.
    response, ctx = home_ctx(owner, f"/?person={savitri}")
    assert response.status_code == 200
    assert ctx["chosen"]["id"] == savitri
    assert len(ctx["other_people"]) == 4
    by_id = {entry["person"]["id"]: entry for entry in ctx["other_people"]}

    assert by_id[ramesh]["label"] == "रमेश"
    assert by_id[ramesh]["overdue_count"] == 2
    assert by_id[ramesh]["oldest_overdue"] == now.day(-5)

    assert by_id[kamala]["label"] == "Kamala"
    assert by_id[kamala]["overdue_count"] == 1
    assert by_id[kamala]["oldest_overdue"] == now.day(-4)

    assert by_id[vasant]["label"] == "Vasant"
    assert by_id[vasant]["overdue_count"] == 1
    assert by_id[vasant]["waiting_count"] == 1
    assert by_id[vasant]["todo_count"] == 1

    assert by_id[nalini]["label"] == "Nalini"
    assert by_id[nalini]["overdue_count"] == 1
    assert by_id[nalini]["soon_visit_count"] == 1

    assert ctx["others_overdue_total"] == 5


def test_default_picks_nearest_visit_and_remembers_choice_in_session(owner, app, now):
    first = owner.add_person("Asha Rao")
    second = owner.add_person("Ravi Rao")
    owner.add_visit(second, now.day(1), doctor="Dr Menon")
    owner.add_visit(first, now.day(10), doctor="Dr Rao")

    _, ctx = home_ctx(owner)
    assert ctx["chosen"]["id"] == second

    # Switching via /?person=ID is remembered on subsequent GET /.
    response, ctx = home_ctx(owner, f"/?person={first}")
    assert response.status_code == 200
    assert ctx["chosen"]["id"] == first
    assert PERSON_COOKIE in response.headers.get("Set-Cookie", "")
    assert "HttpOnly" in response.headers.get("Set-Cookie", "")

    _, ctx = home_ctx(owner)
    assert ctx["chosen"]["id"] == first

    # A new session starts fresh with the nearest visit (even if old cookie remains).
    fresh = Browser(app)
    fresh.login("meera")
    _, ctx = home_ctx(fresh)
    assert ctx["chosen"]["id"] == second

    owner.ok("/logout")
    assert owner.login("meera").status_code == 303
    _, ctx = home_ctx(owner)
    assert ctx["chosen"]["id"] == second


def test_another_familys_person_refused(app, now):
    ours = Browser(app).signup("meera", "Ourfamily")
    theirs = Browser(app).signup("other", "Theirfamily")
    our_person = ours.add_person("Savitri Kulkarni")
    their_person = theirs.add_person("Zzsecret Person")
    theirs.add_follow_up(their_person, "Zztask", due=now.day(-2), who="Other")

    # Explicit ?person= for another family's person is refused with 404.
    response, _ = home_ctx(ours, f"/?person={their_person}")
    assert response.status_code == 404
    assert "Zzsecret" not in text(response)
    assert PERSON_COOKIE not in response.headers.get("Set-Cookie", "")

    # Invalid / missing IDs are also refused.
    for bad in ("999999", "abc", "", "0", "-1"):
        assert ours.get(f"/?person={bad}").status_code == 404

    # Normal Home never lists or names the other family's person.
    response, ctx = home_ctx(ours)
    assert response.status_code == 200
    assert ctx["chosen"]["id"] == our_person
    assert ctx["other_people"] == []
    assert "Zzsecret" not in text(response)
    assert "Zztask" not in text(response)

    # Even if a cookie carries another family's person ID, it is ignored.
    ours.http.set_cookie(PERSON_COOKIE, f"{their_person}.badsignature")
    response, ctx = home_ctx(ours)
    assert response.status_code == 200
    assert ctx["chosen"]["id"] == our_person
    assert "Zzsecret" not in text(response)


def test_empty_family_still_refuses_other_familys_person(app):
    ours = Browser(app).signup("meera", "Ourfamily")
    theirs = Browser(app).signup("other", "Theirfamily")
    their_person = theirs.add_person("Zzsecret Person")

    response, ctx = home_ctx(ours)
    assert response.status_code == 200
    assert ctx["chosen"] is None
    assert ctx["home_medicines"] == []
    assert ctx["other_people"] == []
    assert ctx["others_overdue_total"] == 0

    assert ours.get(f"/?person={their_person}").status_code == 404


def test_short_names_and_pure_helpers():
    people = [
        {"id": 1, "name": "Savitri Kulkarni"},
        {"id": 2, "name": "Savitri Rao"},
        {"id": 3, "name": "रमेश कुलकर्णी"},
    ]
    assert short_names(people) == {
        1: "Savitri Kulkarni",
        2: "Savitri Rao",
        3: "रमेश",
    }
    assert home_dose_cells("0.5-0-1") == ["0.5", "0", "1"]
    assert home_dose_cells("10.25-0-0") is None
    assert home_dose_cells(None) is None

    meds = [{"id": i, "pinned": i == 12} for i in range(1, 13)]
    shown, hidden = split_medicines(meds)
    assert [m["id"] for m in shown] == [1, 2, 3, 4, 5, 6, 7, 12]
    assert [m["id"] for m in hidden] == [8, 9, 10, 11]


def test_existing_home_template_variables_unchanged(owner, now):
    person = owner.add_person("Savitri Kulkarni")
    owner.add_visit(person, now.day(1), doctor="Dr Menon")
    owner.add_follow_up(person, "Book eye check", due=now.day(-1), who="Rohan")
    response, ctx = home_ctx(owner)
    assert response.status_code == 200
    for key in ("persons", "after", "next", "later", "details", "follow_ups", "buy", "finish", "today"):
        assert key in ctx
    page = text(response)
    assert "Book eye check" in page
    assert "Dr Menon" in page


@pytest.mark.parametrize("total, expected_more", [
    (11, 3),
    (15, 7),
    (25, 17),
])
def test_rendered_show_more_medicines(owner, total, expected_more):
    person = owner.add_person("Savitri Kulkarni")
    add_medicines(owner, person, total)
    page = owner.page("/")
    assert f"Show {expected_more} more medicines" in page
    assert f"{total} on the list." in page
    before_more, _, rest = page.partition('<details class="more-meds">')
    closed_part, _, after_more = rest.partition('</details>')
    assert closed_part and after_more
    assert sum(1 for i in range(1, total + 1) if f"Med {i:02d}" in before_more) == 8
    assert sum(1 for i in range(1, total + 1) if f"Med {i:02d}" in closed_part) == expected_more


def test_rendered_changed_and_unrecorded_medicines_outside_closed_part(owner, now):
    person = owner.add_person("Savitri Kulkarni")
    meds = add_medicines(owner, person, 12, strength="5 mg")
    complete_visit(owner, person, now.day(-30))
    owner.change(meds[-1], now.day(-5), strength="10 mg", morning="1", reason="sugar high")
    owner.add_medicine(person, "Zzz Unrecorded", start_date="2025-01-01")
    owner.add_medicine(person, "Zzz Started", morning="1", start_date=now.day(-2))

    page = owner.page("/")
    before_more, _, rest = page.partition('<details class="more-meds">')
    closed_part = rest.partition('</details>')[0]
    assert closed_part
    for name in ("Med 12", "Zzz Unrecorded", "Zzz Started"):
        assert name in before_more
        assert name not in closed_part


def test_rendered_missing_dose_says_dose_not_recorded_never_no_dose(owner):
    person = owner.add_person("Savitri Kulkarni")
    owner.add_medicine(person, "Mystery Pill")
    page = owner.page("/")
    assert "Mystery Pill" in page
    assert "Dose not recorded" in page
    assert "no dose" not in page.lower()


def test_rendered_other_persons_overdue_item_is_named(owner, now):
    savitri = owner.add_person("Savitri Kulkarni")
    ramesh = owner.add_person("रमेश Kulkarni")
    owner.add_visit(savitri, now.day(2), doctor="Dr Sudha Menon")
    owner.add_follow_up(ramesh, "Show sugar report to Dr Rao", due=now.day(-3), who="Meera")

    page = owner.page("/")
    assert "रमेश: Show sugar report to Dr Rao" in page
    assert "Meera" in page
    assert "Overdue since" in page
    assert "1 overdue" in page


def test_malformed_person_cookie_is_ignored(owner, now):
    first = owner.add_person("Asha Rao")
    second = owner.add_person("Ravi Rao")
    # Default person is second (nearest visit).
    owner.add_visit(second, now.day(1), doctor="Dr Menon")

    response = owner.get(f"/?person={first}")
    assert response.status_code == 200
    good = owner.cookie(PERSON_COOKIE)
    assert good

    malformed = (
        f"{first}.é",
        "é.é",
        f"{first}.",
        ".",
        "1" * 30 + ".a",
        good + "x",
        f"{first}.000000000000000000000000",
        "",
    )
    for bad in malformed:
        owner.http.set_cookie(PERSON_COOKIE, bad)
        response, ctx = home_ctx(owner)
        assert response.status_code == 200, bad
        assert ctx["chosen"]["id"] == second, bad

    owner.http.set_cookie(PERSON_COOKIE, good)
    response, ctx = home_ctx(owner)
    assert response.status_code == 200
    assert ctx["chosen"]["id"] == first
