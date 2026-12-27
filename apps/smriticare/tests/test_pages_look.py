"""Checks for small visual fixes on history notes, visit order and active nav tabs."""
import re

from conftest import Browser
from smriticare.wrapup import said_hash


def current_tab(html):
    found = re.search(
        r'<a href="[^"]*" aria-current="page"><span class="bar-icon">.*?</span>'
        r'<span class="bar-word">([^<]+)</span></a>',
        html,
        re.S,
    )
    assert found, "no current nav tab found"
    return found.group(1)


def test_medicine_history_no_double_period(owner):
    person = owner.add_person()
    medicine = owner.add_medicine(person, morning="1")
    owner.change(medicine, "2027-01-02", morning="2", reason="BP was high at home.")
    owner.change(medicine, "2027-01-03", morning="1", reason="Dose lowered")
    html = owner.page(f"/medicines/{medicine}")
    assert "BP was high at home.." not in html
    assert "BP was high at home. " in html
    assert "Dose lowered. " in html


def test_visits_coming_up_nearest_first_and_no_planned_word(owner):
    person = owner.add_person()
    owner.add_visit(person, "2027-02-02", doctor="Dr Two")
    owner.add_visit(person, "2027-01-13", doctor="Dr One")
    owner.add_visit(person, "2027-01-02", doctor="Dr Past")
    html = owner.page(f"/people/{person}/visits")
    assert html.index("Dr Past") < html.index("Dr One") < html.index("Dr Two")
    assert "planned" not in html.lower()
    assert "tag-soon" in html


def test_visits_done_stays_newest_first(owner):
    person = owner.add_person()
    early = owner.add_visit(person, "2027-01-01", doctor="Dr Early")
    late = owner.add_visit(person, "2027-01-03", doctor="Dr Late")
    owner.wrap(early, "said", {"said": "All well", "seen": said_hash(None)})
    owner.wrap(late, "said", {"said": "Still well", "seen": said_hash(None)})
    html = owner.page(f"/people/{person}/visits")
    done = html.index("Done")
    assert done < html.index("Dr Late") < html.index("Dr Early")


def test_nav_tab_for_doctors_and_family(owner):
    person = owner.add_person()
    assert current_tab(owner.page(f"/people/{person}")) == "Files"
    assert current_tab(owner.page("/doctors")) == "Files"
    assert current_tab(owner.page("/follow-ups")) == "Family"
    assert current_tab(owner.page("/family")) == "Family"


def test_nav_tab_for_slip_and_ai_pages(ai_app):
    owner = Browser(ai_app).signup()
    owner.opt_in()
    person = owner.add_person()
    report = owner.upload_slip(person)
    assert current_tab(owner.page(f"/reports/{report}/slip")) == "Files"
    assert current_tab(owner.page("/family/ai")) == "Family"
