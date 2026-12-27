"""Two families with every kind of record: neither can see or change the other (A12)."""
import io
import os
import re
from pathlib import Path

import pytest

from conftest import JPG, Browser, text
from smriticare.wrapup import said_hash
from test_security import fill

PACKAGE = Path(__file__).parent.parent / "smriticare"
TABLES = ("families", "users", "persons", "doctors", "visits", "medicines", "medicine_events", "reports",
          "visit_reports", "questions", "follow_ups", "invites", "ai_consents", "ai_family_days", "slip_reads")


@pytest.fixture
def app(ai_app):
    return ai_app


def populate(owner, now, mark):
    """One of everything, with `mark` in every name. Needs the made-up AI adapter."""
    ids = {}
    ids["person_id"] = person = owner.add_person(f"{mark}person", allergies=f"{mark}allergy")
    ids["medicine_id"] = owner.add_medicine(person, f"{mark}medicine", morning="1", stock="1")
    ids["visit_id"] = visit = owner.add_visit(person, now.day(), doctor=f"Dr {mark}doctor")
    owner.opt_in()
    ids["report_id"] = report = owner.upload_slip(person, title=f"{mark}report")
    owner.read_slip(report)
    owner.edit(f"/visits/{visit}/reports", {"report": str(report)}, f"/visits/{visit}")
    ids["question_id"] = owner.add_question(person, f"{mark}question")
    ids["follow_up_id"] = owner.add_follow_up(person, f"{mark}task", now.day())
    ids["doctor_id"] = owner.newest("doctors")
    owner.invite()
    ids["invite_id"] = owner.newest("invites")
    ids["user_id"] = owner.newest("users")
    return ids


@pytest.fixture
def two(app, now):
    ours = Browser(app).signup("meera", "Ourfamily")
    theirs = Browser(app).signup("other", "Theirfamily")
    their_ids = populate(theirs, now, "Zz")
    Browser(app).join(theirs.invite(), "zzmember")
    their_ids["user_id"] = theirs.value("SELECT id FROM users WHERE google_sub='sub-zzmember'")
    our_ids = populate(ours, now, "Aa")
    return ours, our_ids, theirs, their_ids


def snapshot(browser, family):
    rows = {t: [tuple(r) for r in browser.sql(
        f"SELECT * FROM {t} WHERE {'id' if t == 'families' else 'family_id'}=? ORDER BY 1, 2", family)]
        for t in TABLES}
    folder = Path(browser.app.config["DATA_DIR"]) / "uploads" / str(family)
    rows["files"] = sorted((p.name, p.read_bytes()) for p in folder.iterdir())
    return rows


def their_family(browser):
    return browser.value("SELECT family_id FROM users WHERE google_sub='sub-other'")


def test_every_route_with_an_id_is_not_found_for_another_family(two, app):
    ours, our_ids, theirs, their_ids = two
    values = {**their_ids, "owner_id": their_family(theirs)}
    before = snapshot(theirs, their_family(theirs))
    checked = 0
    for rule in app.url_map.iter_rules():
        if rule.rule in ("/static/<path:filename>", "/join/<token>", "/join/<token>/finish"):
            continue
        if not rule.arguments:
            continue
        unknown = rule.arguments - set(values)
        assert not unknown, f"{rule.rule}: say which record {unknown} names"
        for method in rule.methods & {"GET", "POST"}:
            path = fill(rule, values)
            response = ours.get(path) if method == "GET" else ours.post(path, {"form_key": os.urandom(16).hex()})
            assert response.status_code == 404, (method, path, response.status_code)
            assert "Zz" not in text(response), path
            checked += 1
    assert checked > 50
    assert snapshot(theirs, their_family(theirs)) == before


def test_lists_and_download_show_only_our_family(two):
    import zipfile
    ours, our_ids, theirs, their_ids = two
    for path in ("/", "/people", "/family", "/doctors", "/follow-ups", "/account"):
        assert "Zz" not in ours.page(path), path
    archive = zipfile.ZipFile(io.BytesIO(ours.get("/family/export").data))
    for name in archive.namelist():
        assert "Zz" not in name and b"Zz" not in archive.read(name), name


def test_foreign_ids_inside_forms_and_queries(two, now):
    ours, mine, theirs, other = two
    before = snapshot(theirs, their_family(theirs))
    person, visit = mine["person_id"], mine["visit_id"]

    def refused(path, data=None, **kwargs):
        response = ours.post(path, data, **kwargs) if data is not None else ours.get(path)
        assert response.status_code == 404, (path, data, response.status_code, text(response)[:500])

    refused(f"/visits/{visit}/reports", {"report": str(other["report_id"])})
    refused(f"/people/{person}/visits/new", {"doctor": str(other["doctor_id"]), "visit_date": now.day(),
                                             "form_key": "1" * 32})
    refused(f"/visits/{visit}/edit", {"doctor": str(other["doctor_id"]), "visit_date": now.day()})
    refused(f"/doctors/{mine['doctor_id']}/edit", {"merge": str(other["doctor_id"])})
    refused(f"/visits/{visit}/wrap-up/medicines", {
        "changed_any": "yes", f"med-{other['medicine_id']}-action": "stopped",
        f"med-{other['medicine_id']}-seen": "1", "form_key": "2" * 32})
    refused(f"/visits/{visit}/wrap-up/answers", {f"answer-{other['question_id']}": "x"})
    refused(f"/people/{person}/medicines/new?from={other['medicine_id']}")
    assert snapshot(theirs, their_family(theirs)) == before


def test_records_of_another_person_in_the_same_family_are_refused(owner, now):
    first, second = owner.add_person("One"), owner.add_person("Two")
    medicine = owner.add_medicine(second, morning="1")
    question = owner.add_question(second)
    owner.upload(second)
    report = owner.value("SELECT id FROM reports")
    visit = owner.add_visit(first, now.day())
    assert owner.post(f"/visits/{visit}/reports", {"report": str(report)}).status_code == 404
    owner.wrap(visit, "answers", {f"answer-{question}": "x"}, status=404)
    owner.wrap(visit, "medicines", {"changed_any": "yes", f"med-{medicine}-action": "stopped",
                                    f"med-{medicine}-seen": owner.seen(medicine)}, status=404)
    assert owner.get(f"/people/{first}/medicines/new?from={medicine}").status_code == 404


def test_only_allowed_modules_use_a_raw_connection():
    raw = re.compile(
        r"\bg\.db\b|\bdb\.connect\b|\bdb\.mongo\b|\bdb\.load\b|\bdb\.open\b|\bdb\.get\b"
        r"|\bsqlite3\.connect\b|\._conn\b"
    )
    forbidden_in_init = re.compile(r"\bg\.db\b|\bdb\.connect\b|\bdb\.mongo\b|\bdb\.load\b|\bsqlite3\.connect\b|\._conn\b")
    allowed = {
        "db.py", "store.py", "auth.py", "cli.py", "__init__.py", "admin.py",
        "helper/__init__.py", "helper/usage.py", "helper/routes.py",
    }
    for path in [*PACKAGE.glob("*.py"), *PACKAGE.glob("ai/*.py"), *PACKAGE.glob("helper/*.py")]:
        rel = path.relative_to(PACKAGE).as_posix()
        content = path.read_text(encoding="utf-8")
        if path == PACKAGE / "__init__.py":
            # closes the request's in-memory connection; never opens a raw one,
            # except for the one check at start-up that the database is ready
            check = "if db.version(db.mongo(values)) != db.latest_version():"
            assert content.count(check) == 1
            content = content.replace(check, "")
            assert not forbidden_in_init.findall(content), forbidden_in_init.findall(content)
        elif rel not in allowed:
            found = raw.findall(content)
            assert not found, f"{rel}: {found}"


def test_the_store_refuses_a_query_without_the_family(app):
    import sqlite3
    from smriticare.store import FamilyStore
    conn = sqlite3.connect(":memory:")
    try:
        with pytest.raises(ValueError):
            FamilyStore(conn, 1).query("SELECT * FROM persons")
    finally:
        conn.close()
