"""Second QA round: dates stay in order, typed text survives, and nothing is overwritten."""
import html
import random
import re
from datetime import date
from html.parser import HTMLParser

import pytest

from conftest import FAKE, Browser, text
from test_qa import choose, unchanged

PAGE = {"page": "1"}  # the marker every form in a browser carries


@pytest.fixture
def family(owner):
    other = Browser(owner.app)
    other.join(owner.invite(), "rohan")
    return owner, other


def events(owner):
    return [tuple(r) for r in owner.sql("SELECT medicine_id, kind, event_date, visit_id FROM medicine_events ORDER BY id")]


def doctor_of(owner, visit):
    return str(owner.value("SELECT doctor_id FROM visits WHERE id=?", visit))


def move(owner, visit, when, status=303, **more):
    path = f"/visits/{visit}/edit"
    data = {"doctor": doctor_of(owner, visit), "visit_date": when, **more}
    return owner.ok(path, {"base": owner.base(path), **data}, status=status)


# --- 1. medicine dates stay valid -----------------------------------------------

@pytest.mark.parametrize("record", ["medicines", "said", "answers"])
def test_a_visit_that_happened_cannot_move_to_the_future(owner, now, record):
    person = owner.add_person()
    question = owner.add_question(person)
    visit = owner.add_visit(person, now.day(-2))
    if record == "medicines":
        owner.wrap(visit, "medicines", {"changed_any": "yes", "new-0-name": "Amlo"})
    elif record == "said":
        owner.wrap(visit, "said", {"said": "ok", "seen": owner.base_said(visit)})
    else:
        owner.wrap(visit, "answers", {f"answer-{question}": "yes"})
    owner.ok(f"/visits/{visit}/reopen")
    before = events(owner)
    page = text(move(owner, visit, now.day(5), status=400, tell_doctor="kept text"))
    assert "This visit already happened. To book the next one, add a new visit" in page
    assert f'href="/people/{person}/visits/new"' in page and "kept text" in page
    assert events(owner) == before and owner.value("SELECT visit_date FROM visits") == now.day(-2)


def test_a_completed_visit_says_the_same(owner, now):
    visit = owner.add_visit(owner.add_person(), now.day(-2))
    unchanged(owner, visit)
    assert "already happened" in text(move(owner, visit, now.day(5), status=400))


def test_a_planned_visit_with_nothing_recorded_moves_freely(owner, now):
    visit = owner.add_visit(owner.add_person(), now.day(2))
    move(owner, visit, now.day(30))


@pytest.mark.parametrize("target, later", [(-9, -3), (-1, -3)])
def test_a_move_that_breaks_a_history_is_refused_in_full(owner, now, target, later):
    person = owner.add_person()
    amlo = owner.add_medicine(person, "Amlo", strength="5 mg", morning="1", start_date=now.day(-30))
    telma = owner.add_medicine(person, "Telma", strength="40 mg", morning="1", start_date=now.day(-30))
    visit = owner.add_visit(person, now.day(-5))
    if target < -5:  # an earlier change that the moved one would jump behind
        owner.change(telma, now.day(-7), strength="80 mg", morning="1")
    owner.wrap(visit, "medicines", {"changed_any": "yes",
                                    **choose(owner, amlo, "changed", strength="10 mg", morning="1"),
                                    **choose(owner, telma, "changed", strength="20 mg", morning="1")})
    if target > -5:  # a later change that the moved one would jump past
        owner.change(telma, now.day(later), strength="80 mg", morning="1")
    before = events(owner)
    page = text(move(owner, visit, now.day(target), status=400, place="typed place"))
    from smriticare.fmt import day
    clash = now.day(-7 if target < -5 else later)
    assert "Telma" in page and day(clash) in page and 'value="typed place"' in page
    assert events(owner) == before and owner.value("SELECT visit_date FROM visits") == now.day(-5)


def test_a_move_before_the_start_is_refused(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, "Amlo", strength="5 mg", morning="1", start_date=now.day(-10))
    visit = owner.add_visit(person, now.day(-5))
    owner.wrap(visit, "medicines", {"changed_any": "yes", **choose(owner, medicine, "stopped")})
    assert "Amlo" in text(move(owner, visit, now.day(-20), status=400))


def valid_history(owner, today):
    """The invariant, worked out here rather than by the code under test."""
    for medicine in owner.sql("SELECT * FROM medicines WHERE status<>'void'"):
        live = []
        for e in owner.sql("SELECT * FROM medicine_events WHERE medicine_id=? ORDER BY id", medicine["id"]):
            assert e["event_date"] is None or e["event_date"] <= today, "an event in the future"
            if e["kind"] in ("changed", "stopped"):
                live.append((e["kind"], e["event_date"]))
            elif e["kind"] == "stop_undone":
                del live[max(i for i, (kind, _) in enumerate(live) if kind == "stopped")]
        dates = [d for d in (medicine["start_date"], *(d for _, d in live)) if d]
        assert dates == sorted(dates) and all(d <= today for d in dates), (medicine["name"], medicine["start_date"], live)


@pytest.mark.parametrize("seed", range(6))
def test_no_sequence_of_actions_breaks_the_invariant(owner, now, seed):
    rng = random.Random(seed)
    person = owner.add_person()
    meds = [owner.add_medicine(person, f"Med{i}", morning="1", start_date=now.day(-40)) for i in range(2)]
    visits = [owner.add_visit(person, now.day(-rng.randrange(1, 30))) for _ in range(3)]
    for step in range(60):
        m, v = rng.choice(meds), rng.choice(visits)
        when, night = now.day(rng.randrange(-45, 3)), str(rng.randrange(1, 9))
        seen = owner.seen(m)
        action = rng.choice(["change", "correct", "stop", "undo", "move", "wrapchange", "wrapstop", "void"])
        if action == "change":
            r = owner.post(f"/medicines/{m}/change", {"seen": seen, "date": when, "night": night})
        elif action == "correct":
            r = owner.post(f"/medicines/{m}/correct", {"seen": seen, "name": f"Med{meds.index(m)}", "night": night,
                                                      "start_date": rng.choice([when, ""])})
        elif action == "stop":
            r = owner.post(f"/medicines/{m}/stop", {"seen": seen, "date": when})
        elif action == "undo":
            r = owner.post(f"/medicines/{m}/undo-stop", {"dup": "1"})
        elif action == "void":
            r = owner.post(f"/medicines/{m}/void") if rng.random() < 0.1 else None
        elif action == "move":
            path = f"/visits/{v}/edit"
            r = owner.post(path, {"base": owner.base(path), "doctor": doctor_of(owner, v), "visit_date": when})
        else:
            fields = {"night": night} if action == "wrapchange" else {}
            data = choose(owner, m, "changed" if action == "wrapchange" else "stopped", **fields)
            r = owner.post(f"/visits/{v}/wrap-up/medicines",
                           {"changed_any": "yes", "form_key": f"{seed:02d}{step:030d}", **data})
        assert r is None or r.status_code < 500, (seed, step, action, text(r)[-2000:])
        valid_history(owner, now.day())


# --- 2. only what this person edited is written -----------------------------------

def hidden(page, name):
    return html.unescape(re.search(rf'name="{name}"[^>]*?value="([^"]*)"', page)[1])


def test_wrapup_conflict_keeps_strength_and_pattern_apart(family, now):
    owner, other = family
    person = owner.add_person()
    medicine = owner.add_medicine(person, "Amlo", strength="5 mg", morning="1")
    visit = owner.add_visit(person, now.day())
    opened = owner.get(f"/visits/{visit}/wrap-up").get_data(as_text=True)
    mine = {"changed_any": "yes", **choose(owner, medicine, "changed", strength="5 mg", morning="1",
                                           afternoon="0", night="1", other="", units="2"),
            f"med-{medicine}-base": hidden(opened, f"med-{medicine}-base")}
    other.change(medicine, now.day(), strength="10 mg", morning="1")
    page = owner.wrap(visit, "medicines", mine, status=409).get_data(as_text=True)
    assert hidden(page, f"med-{medicine}-strength") == "10 mg" and hidden(page, f"med-{medicine}-night") == "1"
    again = {"changed_any": "yes"}
    for name in ("action", "seen", "base", "strength", "morning", "afternoon", "night", "other", "units"):
        key = f"med-{medicine}-{name}"
        again[key] = "changed" if name == "action" else hidden(page, key)
    owner.wrap(visit, "medicines", again)
    assert tuple(owner.sql("SELECT strength, pattern FROM medicines")[0]) == ("10 mg", "1-0-1")


def test_change_page_conflict_keeps_strength_and_pattern_apart(family, now):
    owner, other = family
    medicine = owner.add_medicine(owner.add_person(), strength="5 mg", morning="1")
    path, seen = f"/medicines/{medicine}/change", owner.seen(medicine)
    opened = owner.base(path)
    other.change(medicine, now.day(), strength="10 mg", morning="1")
    page = owner.ok(path, {"base": opened, "seen": seen, "date": now.day(), "strength": "5 mg", "morning": "1",
                           "afternoon": "0", "night": "1", "other": "", "units": ""},
                    status=409).get_data(as_text=True)
    assert hidden(page, "strength") == "10 mg" and hidden(page, "night") == "1"


def test_an_untouched_said_box_shows_the_saved_words(family, now):
    owner, other = family
    visit = owner.add_visit(owner.add_person(), now.day())
    seen = owner.base_said(visit)
    other.wrap(visit, "said", {"said": "theirs", "seen": seen})
    page = text(owner.wrap(visit, "said", {"said": "x", "seen": seen}, status=409))
    assert "theirs" in page
    owner.wrap(visit, "said", {"said": "theirs", "seen": seen})


# --- 3. removed meanwhile: keep the words -----------------------------------------

def test_a_removed_doctor_keeps_the_form(owner, now):
    person = owner.add_person()
    visit = owner.add_visit(person, now.day(2), doctor="Dr Gone")
    gone = doctor_of(owner, visit)
    owner.ok(f"/visits/{visit}/delete")
    page = text(owner.ok(f"/people/{person}/visits/new", {**PAGE, "doctor": gone, "visit_date": now.day(3),
                                                         "tell_doctor": "my words", "form_key": "a" * 32},
                         status=400))
    assert "my words" in page and "That doctor was changed or removed" in page


def test_removed_records_never_give_a_bare_404(family, now):
    owner, other = family
    person = owner.add_person()
    visit = owner.add_visit(person, now.day())
    question = owner.add_question(person)
    follow = owner.add_follow_up(person, "Book", now.day())
    base = owner.base(f"/follow-ups/{follow}/edit")
    other.ok(f"/follow-ups/{follow}/delete")
    other.ok(f"/questions/{question}/delete")
    for path, data in ((f"/follow-ups/{follow}/edit", {"base": base, "task": "typed words"}),
                       (f"/questions/{question}/edit", {"base": "{}", "edit_text": "typed words"}),
                       (f"/visits/{visit}/wrap-up/answers", {f"answer-{question}": "typed words"})):
        page = text(owner.ok(path, {**PAGE, **data}, status=409))
        assert "changed or removed" in page and "typed words" in page, path


def test_every_form_carries_the_marker(owner, now):
    person = owner.add_person()
    page = owner.page(f"/people/{person}/edit")
    assert page.count('<input type="hidden" name="page"') == page.count('<input type="hidden" name="csrf"') > 0


def test_a_medicine_stopped_meanwhile_keeps_what_was_typed(family, now):
    owner, other = family
    person = owner.add_person()
    medicine = owner.add_medicine(person, "Amlo", morning="1")
    visit = owner.add_visit(person, now.day())
    path = f"/medicines/{medicine}/change"
    seen = owner.seen(medicine)
    mine = {"changed_any": "yes", **choose(owner, medicine, "changed", strength="77 mg", night="1")}
    other.stop(medicine, now.day())
    assert "77 mg" in text(owner.wrap(visit, "medicines", mine, status=409))
    page = text(owner.ok(path, {"seen": seen, "date": now.day(), "strength": "88 mg"}, status=409))
    assert "88 mg" in page


# --- 4. a doctor with no details -----------------------------------------------------

def test_a_detail_for_a_doctor_without_any_asks(owner, now):
    person = owner.add_person()
    first = owner.add_visit(person, now.day(-5), doctor="Dr Sharma")
    path = f"/people/{person}/visits/new"
    data = {"doctor": "new", "doctor_name": "Dr Sharma", "specialty": "dentist", "visit_date": now.day(1),
            "form_key": "b" * 32}
    assert "Same doctor?" in text(owner.ok(path, data, status=409))
    owner.ok(path, {**data, "same_doctor": doctor_of(owner, first)})
    assert owner.value("SELECT COUNT(*) FROM doctors") == 1
    assert owner.value("SELECT specialty FROM visits WHERE id=?", first) == "dentist"


# --- 5, 6, 7 ---------------------------------------------------------------------------

def test_emptying_the_only_answer_keeps_theirs(family, now):
    owner, other = family
    person = owner.add_person()
    question = owner.add_question(person)
    visit = owner.add_visit(person, now.day())
    owner.wrap(visit, "answers", {f"answer-{question}": "March"})
    page = other.wrap(visit, "answers", {f"answer-{question}": "April"}, status=409).get_data(as_text=True)
    other.wrap(visit, "answers", {f"answer-{question}": "", f"replace-{question}": hidden(page, f"replace-{question}")})
    assert owner.value("SELECT answer FROM questions") == "March"


def test_choosing_reports_is_versioned(family, now):
    owner, other = family
    person = owner.add_person()
    for title in ("One", "Two"):
        owner.upload(person, title=title)
    one, two = (str(r[0]) for r in owner.sql("SELECT id FROM reports ORDER BY id"))
    visit = owner.add_visit(person, now.day(2))
    path, form_page = f"/visits/{visit}/reports", f"/visits/{visit}"
    opened = owner.base(form_page, path)
    other.edit(path, {"report": two}, form_page)
    page = owner.ok(path, {"base": opened, "report": one}, status=409).get_data(as_text=True)
    assert "Rohan" in text_of(page) and [r[0] for r in owner.sql("SELECT report_id FROM visit_reports")] == [int(two)]
    assert re.findall(r'name="report" value="(\d+)" checked', page) == sorted([one, two], reverse=True)
    owner.ok(path, {"base": hidden(page, "base"), "report": [one, two]})
    assert len(owner.sql("SELECT * FROM visit_reports")) == 2


def text_of(page):
    return html.unescape(page)


def test_undoing_a_stop_asks_when_the_name_is_already_current(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, "Warfarin")
    owner.stop(medicine, now.day())
    owner.add_medicine(person, "warfarin")
    path = f"/medicines/{medicine}/undo-stop"
    page = text(owner.ok(path, status=409))
    assert "Already on the list. Same medicine?" in page and 'name="dup"' in page
    owner.ok(path, {"dup": "1"})


# --- mutants ------------------------------------------------------------------------------

def test_a_change_dated_before_the_count_leaves_the_count(owner, now):
    medicine = owner.add_medicine(owner.add_person(), morning="1", stock="10", start_date=now.day(-10))
    owner.change(medicine, now.day(-3), night="2")
    assert tuple(owner.sql("SELECT stock_milli, stock_date FROM medicines")[0]) == (10000, now.day())


def test_only_what_is_dated_on_the_visit_moves_with_it(owner, now):
    person = owner.add_person()
    old = owner.add_medicine(person, "Old", morning="1", start_date=now.day(-30))
    visit = owner.add_visit(person, now.day(-2))
    owner.wrap(visit, "medicines", {"changed_any": "yes", "new-0-name": "Fresh",
                                    **choose(owner, old, "changed", night="1", date=now.day(-5))})
    fresh = owner.value("SELECT id FROM medicines WHERE name='Fresh'")
    owner.ok(f"/medicines/{fresh}/correct", {"seen": owner.seen(fresh), "name": "Fresh",
                                             "start_date": now.day(-20)})
    move(owner, visit, now.day(-1))
    assert owner.value("SELECT start_date FROM medicines WHERE id=?", fresh) == now.day(-20)
    assert owner.value("SELECT event_date FROM medicine_events WHERE medicine_id=? AND kind='changed'", old) == now.day(-5)


def test_home_does_not_list_todays_visit_as_past(owner, now):
    owner.add_visit(owner.add_person(), now.day(), doctor="Dr Today")
    assert owner.page("/").count("Dr Today") == 1


# --- security: ids and names -------------------------------------------------------------

@pytest.mark.parametrize("value", ["9223372036854775808", "9" * 40, "0"])
def test_no_id_route_fails_on_an_unusable_number(make_app, value):
    app = make_app(**FAKE)
    owner = Browser(app).signup()
    owner.opt_in()
    checked = 0
    for rule in app.url_map.iter_rules():
        if not rule.arguments or rule.rule in ("/static/<path:filename>", "/join/<token>", "/join/<token>/finish"):
            continue
        path = re.sub(r"<(?:\w+:)?\w+>", value, rule.rule)
        for method in rule.methods & {"GET", "POST"}:
            response = owner.get(path) if method == "GET" else owner.post(path, {"form_key": "c" * 32})
            assert response.status_code == 404, (method, path, response.status_code)
            checked += 1
    assert checked > 50


@pytest.mark.parametrize("name", ["#", " .-! ", "💊"])
def test_a_name_with_no_letters_or_numbers_is_a_field_error(owner, now, name):
    person = owner.add_person()
    visit = owner.add_visit(person, now.day(1))
    data = {"doctor": "new", "doctor_name": name, "visit_date": now.day(2)}
    for key in ("d" * 32, "e" * 32):
        page = text(owner.ok(f"/people/{person}/visits/new", {**data, "form_key": key}, status=400))
        assert "Use at least one letter or number" in page
    doctor = doctor_of(owner, visit)
    owner.ok(f"/doctors/{doctor}/edit", {"base": "{}", "name": name}, status=400)
    page = text(owner.ok(f"/people/{person}/medicines/new", {"name": name, "form_key": "f" * 32}, status=400))
    assert "Use at least one letter or number" in page
    assert owner.value("SELECT COUNT(*) FROM medicines") == 0


# --- an unselected radio sends nothing ---------------------------------------------------

class Sent(HTMLParser):
    """What a browser would post for the form with this action: no field at all for a radio or
    checkbox nobody ticked."""

    def __init__(self, action):
        super().__init__()
        self.action, self.inside, self.data, self.area, self.select = action, False, {}, None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.inside = "action" not in a or a["action"].endswith(self.action)
        if not self.inside or not a.get("name") and tag != "option":
            return
        if tag == "input":
            if a.get("type") in ("radio", "checkbox"):
                if "checked" in a:
                    self.data[a["name"]] = a.get("value", "on")
            elif a.get("type") != "file":
                self.data[a["name"]] = a.get("value") or ""
        elif tag == "textarea":
            self.area, self.data[a["name"]] = a["name"], ""
        elif tag == "select":
            self.select = a["name"]
        elif tag == "option" and self.select and ("selected" in a or self.select not in self.data):
            self.data[self.select] = a.get("value", "")

    def handle_data(self, data):
        if self.area:
            self.data[self.area] += data

    def handle_endtag(self, tag):
        if tag == "textarea":
            self.area = None
        elif tag == "form":
            self.inside = False


def sent(response, action, **typed):
    parser = Sent(action)
    parser.feed(response.get_data(as_text=True))
    assert parser.data, f"no form for {action}"
    return {**parser.data, **{key.replace("__", "-"): value for key, value in typed.items()}}


@pytest.mark.parametrize("answer, then", [("yes", None), ("yes", "stopped"), ("no", None)])
def test_saving_again_without_choosing_saves_nothing(owner, now, answer, then):
    person = owner.add_person()
    medicine = owner.add_medicine(person, "Amlo", strength="5 mg", morning="1")
    owner.add_medicine(person, "Telma", morning="1")
    visit = owner.add_visit(person, now.day())
    path, prefix = f"/visits/{visit}/wrap-up/medicines", f"med-{medicine}-"
    first = sent(owner.get(f"/visits/{visit}/wrap-up"), "/medicines", changed_any=answer)
    first[prefix + "strength"] = "10 mg"
    if then:
        first[prefix + "action"] = then
    before = events(owner)
    page = owner.post(path, first)
    for _ in range(3):  # pressing Save again, untouched
        assert page.status_code == 400 and "Did the doctor change it?" in text(page)
        again = sent(page, "/medicines")
        assert prefix + "action" not in again and again[prefix + "strength"] == "10 mg"
        page = owner.post(path, again)
    assert events(owner) == before
    assert owner.value("SELECT medicines_reviewed FROM visits") == 0


def test_a_row_without_an_answer_is_never_skipped(owner, now):
    person = owner.add_person()
    medicine = owner.add_medicine(person, "Amlo", morning="1")
    visit = owner.add_visit(person, now.day())
    data = sent(owner.get(f"/visits/{visit}/wrap-up"), "/medicines", changed_any="no")
    del data[f"med-{medicine}-action"]
    page = owner.ok(f"/visits/{visit}/wrap-up/medicines", data, status=400)
    assert "Choose Same, Changed or Stopped for Amlo." in text(page)
    assert f"med-{medicine}-action" not in sent(page, "/medicines")
    assert owner.value("SELECT medicines_reviewed FROM visits") == 0


def test_the_other_questions_ask_again_when_left_unanswered(owner, app, now):
    person = owner.add_person()
    owner.add_medicine(person, "Amlo", morning="1")
    owner.add_visit(person, now.day(-3), doctor="Dr Sharma")
    visit = owner.add_visit(person, now.day())

    def twice(page_path, action, status, words, **typed):
        page = owner.post(action, sent(owner.get(page_path), action, **typed))
        for _ in range(2):
            assert page.status_code == status and words in text(page), (action, page.status_code)
            page = owner.post(action, sent(page, action))

    twice(f"/visits/{visit}/wrap-up", f"/visits/{visit}/wrap-up/medicines", 400, "Please choose one.")
    twice(f"/people/{person}/medicines/new", f"/people/{person}/medicines/new", 409, "Same medicine?", name="Amlo")
    twice(f"/people/{person}/visits/new", f"/people/{person}/visits/new", 409, "Same doctor?",
          doctor="new", doctor_name="Dr Sharma", specialty="dentist", visit_date=now.day(2))
    twice("/people/new", "/people/new", 400, "Choose", name="Ravi", birth_year="1950")
    assert owner.value("SELECT COUNT(*) FROM persons") == 1
    assert owner.value("SELECT COUNT(*) FROM visits") == 2
    assert owner.value("SELECT medicines_reviewed FROM visits WHERE id=?", visit) == 0


@pytest.mark.parametrize("base", ['{"reports": 5}', '{"reports": null}', '{"reports": "\u00b2,x,' + "9" * 40 + '"}',
                                  "[1]", "nonsense", '{"reports": ["1"]}'])
def test_a_hand_edited_version_is_never_a_500(owner, now, base):
    person = owner.add_person()
    owner.upload(person)
    medicine = owner.add_medicine(person, "Amlo", morning="1")
    visit = owner.add_visit(person, now.day())
    report = str(owner.value("SELECT id FROM reports"))
    owner.edit(f"/visits/{visit}/reports", {"report": report}, f"/visits/{visit}")
    assert owner.post(f"/visits/{visit}/reports", {"base": base}).status_code in (303, 400, 409)
    for path, data in ((f"/visits/{visit}/edit", {"base": base, "visit_date": now.day()}),
                       (f"/people/{person}/edit", {"base": base, "name": "X", "birth_year": "1950"}),
                       (f"/medicines/{medicine}/change", {"base": base, "seen": base, "date": now.day()}),
                       (f"/visits/{visit}/wrap-up/medicines",
                        {"changed_any": "yes", "form_key": "a" * 32, f"med-{medicine}-base": base,
                         f"med-{medicine}-seen": base, f"med-{medicine}-action": "stopped"})):
        assert owner.post(path, data).status_code < 500, path
