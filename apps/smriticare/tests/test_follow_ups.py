"""Follow-ups (A7)."""
from conftest import text


def test_overdue_on_home_until_done(owner, now):
    person = owner.add_person()
    follow = owner.add_follow_up(person, due=now.day(-1))
    home = owner.page("/")
    assert "Overdue since 3 Jan" in home and "Book eye check" in home and "Rohan" in home
    owner.ok(f"/follow-ups/{follow}/done", {"back": "home"})
    first = owner.value("SELECT done_at FROM follow_ups")
    now.advance(seconds=60)
    owner.ok(f"/follow-ups/{follow}/done")  # a second tap changes nothing
    assert owner.value("SELECT done_at FROM follow_ups") == first
    assert "Book eye check" not in owner.page("/")
    assert "Done (1)" in owner.page("/follow-ups")
    owner.ok(f"/follow-ups/{follow}/undone")
    assert "Book eye check" in owner.page("/")


def test_due_today_is_not_overdue(owner, now):
    person = owner.add_person()
    owner.add_follow_up(person, due=now.day())
    home = owner.page("/")
    assert "Due today" in home and "Overdue since" not in home
    assert "Overdue since" not in owner.page("/follow-ups")


def test_home_shows_the_coming_week_only(owner, now):
    person = owner.add_person()
    owner.add_follow_up(person, "soon", now.day(7))
    owner.add_follow_up(person, "later", now.day(8))
    home = owner.page("/")
    assert "soon" in home and "later" not in home
    assert "later" in owner.page("/follow-ups")


def test_edit_delete_and_validation(owner, now):
    person = owner.add_person()
    follow = owner.add_follow_up(person, due=now.day(), who="")
    assert owner.value("SELECT owner_name FROM follow_ups") == "Meera"
    owner.page(f"/follow-ups/{follow}/edit")
    owner.edit(f"/follow-ups/{follow}/edit", {"task": "New", "owner_name": "Asha", "due_date": now.day(2)})
    bad = owner.ok(f"/people/{person}/follow-ups", {"task": "", "due_date": "x", "form_key": "e" * 32}, status=400)
    assert "Please fill this in." in text(bad) and "real date" in text(bad)
    owner.ok(f"/follow-ups/{follow}/delete")
    assert owner.value("SELECT COUNT(*) FROM follow_ups") == 0


def test_calendar_files(owner, app, now):
    person = owner.add_person("Zzperson")
    follow = owner.add_follow_up(person, "Book; eye, check", now.day(5))
    response = owner.get(f"/follow-ups/{follow}/calendar.ics")
    assert response.mimetype == "text/calendar" and "attachment" in response.headers["Content-Disposition"]
    body = text(response)
    assert "SUMMARY:Book\\; eye\\, check" in body and "DTSTART;VALUE=DATE:20270109" in body
    assert f"UID:followup-{follow}@localhost:8000" in body and "Zzperson" not in body

    visit = owner.add_visit(person, now.day(1), visit_time="11:30", place="Lakeside", reason="Zzreason")
    body = text(owner.get(f"/visits/{visit}/calendar.ics"))
    assert "SUMMARY:Visit: Dr Sudha Menon" in body and "DTSTART:20270105T060000Z" in body
    assert "LOCATION:Lakeside" in body and "Zz" not in body
