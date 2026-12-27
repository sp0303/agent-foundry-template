"""Tests for smriticare.helper.browser and smriticare.helper_rules."""
import pytest

from conftest import Browser
from smriticare import helper_rules as rules
from smriticare.helper import browser


def _cookie(owner):
    value = owner.cookie("smriticare_session")
    return f"smriticare_session={value}" if value else ""


def test_every_route_is_decided_in_rules(app):
    allowed = set(rules.PAGES) | set(rules.ACTIONS)
    assert not (allowed & rules.NOT_ALLOWED), "endpoint listed as both allowed and not allowed"
    for rule in app.url_map.iter_rules():
        endpoint = rule.endpoint
        if endpoint.startswith("helper.") or endpoint.startswith("admin."):
            assert endpoint not in allowed, (
                f"helper/admin endpoint must not be allowed: {endpoint}"
            )
            assert endpoint in rules.NOT_ALLOWED, (
                f"helper/admin endpoint missing from NOT_ALLOWED: {endpoint}"
            )
        else:
            assert endpoint in allowed or endpoint in rules.NOT_ALLOWED, (
                f"undecided endpoint: {endpoint}"
            )


def test_rules_never_allow_sensitive_endpoints():
    forbidden = {
        "auth.login", "auth.signup", "auth.signup_finish", "auth.logout",
        "auth.join", "auth.join_finish", "auth.account",
        "public.welcome", "public.sample", "public.privacy", "public.goodbye",
        "family.rename", "family.remove", "family.export", "family.delete",
        "reports.file", "visits.calendar_file", "follow_ups.calendar_file",
        "slip.consent", "slip.off", "slip.read", "slip.check", "slip.discard",
    }
    allowed = set(rules.PAGES) | set(rules.ACTIONS)
    assert not (allowed & forbidden)
    assert all(mode in ("now", "ask") for mode in rules.ACTIONS.values())
    assert rules.ACTIONS["questions.index"] == "now"
    assert rules.ACTIONS["follow_ups.add"] == "now"
    assert rules.ACTIONS["follow_ups.done"] == "now"
    assert rules.ACTIONS["follow_ups.undone"] == "now"
    assert rules.ACTIONS["medicines.new"] == "ask"
    assert rules.ACTIONS["medicines.change_page"] == "ask"
    assert rules.ACTIONS["medicines.stop_page"] == "ask"
    assert rules.ACTIONS["reports.new"] == "ask"
    assert rules.ACTIONS["reports.delete"] == "ask"
    assert rules.ACTIONS["family.invite"] == "ask"
    assert rules.PHOTO is True


def test_open_page_reads_home_and_refuses_disallowed(app):
    owner = Browser(app).signup()
    owner.add_person("Savitri")
    with app.test_request_context("/", headers={"Cookie": _cookie(owner)}):
        page = browser.open_page("/")
        assert page.status == 200
        assert page.title
        assert any(path.startswith("/people") for _label, path in page.links)

        with pytest.raises(browser.Refused):
            browser.open_page("/account")
        with pytest.raises(browser.Refused):
            browser.open_page("/family/export")
        with pytest.raises(browser.Refused):
            browser.open_page("/login")
        with pytest.raises(browser.Refused):
            browser.open_page("https://example.com/")
        with pytest.raises(browser.Refused):
            browser.open_page("//example.com/people")


def test_nested_helper_request_is_refused(app):
    owner = Browser(app).signup()
    with app.test_request_context(
        "/",
        headers={"Cookie": _cookie(owner)},
        environ_overrides={"app.helper": True},
    ):
        with pytest.raises(browser.Refused):
            browser.open_page("/")


def test_new_question_prepare_and_send(app):
    owner = Browser(app).signup()
    person = owner.add_person("Savitri")
    url = f"/people/{person}/questions"
    with app.test_request_context(url, headers={"Cookie": _cookie(owner)}):
        page = browser.open_page(url)
        assert page.forms
        form = page.forms[0]
        field_names = [f.name for f in form.fields]
        assert "csrf" not in field_names
        assert "form_key" not in field_names
        assert "text" in field_names

        prepared = browser.prepare(
            url,
            form.number,
            [{"name": "text", "value": "Why are the feet swelling?"}],
        )
        assert prepared.endpoint == "questions.index"
        assert prepared.mode == "now"
        assert any(old == "" and new == "Why are the feet swelling?" for _label, old, new in prepared.changes)

        result = browser.send(prepared)
        assert result["state"] == "done"
        assert "Why are the feet swelling?" in result["text"]


def test_prepare_refuses_unknown_field_and_bad_option(app, now):
    owner = Browser(app).signup()
    person = owner.add_person("Savitri")
    url = f"/people/{person}/reports/new"
    with app.test_request_context(url, headers={"Cookie": _cookie(owner)}):
        page = browser.open_page(url)
        form = page.forms[0]
        field_names = [f.name for f in form.fields]
        assert "csrf" not in field_names
        assert "form_key" not in field_names
        assert any(f.name == "kind" and f.type == "select" for f in form.fields)

        with pytest.raises(browser.Refused):
            browser.prepare(url, form.number, {"csrf": "bad"})
        with pytest.raises(browser.Refused):
            browser.prepare(url, form.number, {"no_such_field": "x"})
        with pytest.raises(browser.Refused):
            browser.prepare(url, form.number, {"kind": "not-a-kind"})
        with pytest.raises(browser.Refused):
            browser.prepare(url, form.number, {}, button="no such button")

        prepared = browser.prepare(
            url,
            form.number,
            {"title": "Blood test", "report_date": now.day(), "kind": "blood"},
        )
        assert prepared.endpoint == "reports.new"
        assert prepared.mode == "ask"


def test_send_returns_errors_on_400(app):
    owner = Browser(app).signup()
    person = owner.add_person("Savitri")
    url = f"/people/{person}/questions"
    with app.test_request_context(url, headers={"Cookie": _cookie(owner)}):
        prepared = browser.prepare(url, 1, {"text": ""})
        result = browser.send(prepared)
        assert result["state"] == "errors"
        assert result["errors"]


def test_send_returns_gone_on_exception(app, monkeypatch):
    owner = Browser(app).signup()
    person = owner.add_person("Savitri")
    url = f"/people/{person}/questions"
    with app.test_request_context(url, headers={"Cookie": _cookie(owner)}):
        prepared = browser.prepare(url, 1, {"text": "Will fail"})

        def boom(*_args, **_kwargs):
            raise RuntimeError("db down")

        monkeypatch.setattr(browser, "_wsgi_call", boom)
        result = browser.send(prepared)
        assert result["state"] == "gone"


def test_text_is_truncated_to_6000(app, now):
    owner = Browser(app).signup()
    person = owner.add_person("Savitri", allergies="a" * 1000, conditions="c" * 1000)
    for n in range(20):
        owner.add_question(person, f"Q{n} " + ("x" * 490))
    url = f"/people/{person}/questions"
    with app.test_request_context(url, headers={"Cookie": _cookie(owner)}):
        page = browser.open_page(url)
        assert len(page.text) == 6000


def test_target_describes_owned_records_and_refuses_unknown(app, now):
    owner = Browser(app).signup("meera", "Kulkarni", email="meera@example.test")
    person = owner.add_person("Savitri")
    med = owner.add_medicine(person, "Metformin", strength="500 mg", morning="1", night="1")
    visit = owner.add_visit(person, now.day(), doctor="Dr Sudha Menon")
    report = owner.upload_slip(person, title="Lab slip", date=now.day())

    other = Browser(app).signup("other", "Rao", email="other@example.test")
    other_person = other.add_person("Someone Else")

    with app.test_request_context("/", headers={"Cookie": _cookie(owner)}):
        app.preprocess_request()
        assert rules.target(
            f"/people/{person}/medicines/new",
            {"name": "Aspirin", "strength": "75 mg", "morning": "1"},
        ) == "Savitri: Aspirin, 75 mg, morning 1"
        assert rules.target(f"/medicines/{med}/stop") == "Savitri: Metformin, 500 mg, morning 1, night 1"
        assert rules.target(f"/people/{person}/delete") == "Savitri's file"
        assert "Savitri: visit to Dr Sudha Menon" in rules.target(f"/visits/{visit}/delete")
        assert "Savitri: Lab slip" in rules.target(f"/reports/{report}/delete")
        assert rules.target("/family/invites") == "Kulkarni family: invite link"
        assert rules.target(f"/people/{other_person}/medicines/new", {"name": "X"}) == ""
        assert rules.target("/no-such-path") == ""
