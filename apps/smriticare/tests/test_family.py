"""Download and deletion (A14), members, plan, people and doctors."""
import csv
import io
import json
import re
import zipfile
from pathlib import Path

import pytest

from conftest import JPG, PASSWORD, PDF, Browser, text
from smriticare.wrapup import said_hash
from test_isolation import populate


@pytest.fixture
def app(ai_app):
    return ai_app


def full_family(owner, now):
    """Records that point at each other: answered questions, events, reports and follow-ups on visits."""
    ids = populate(owner, now, "Aa")
    visit, medicine = ids["visit_id"], ids["medicine_id"]
    owner.wrap(visit, "answers", {f"answer-{ids['question_id']}": "=SUM(1)"})
    owner.wrap(visit, "medicines", {"changed_any": "yes", f"med-{medicine}-action": "stopped",
                                    f"med-{medicine}-seen": owner.seen(medicine)})
    owner.wrap(visit, "photo", {"photo": (io.BytesIO(JPG), "p.jpg")}, content_type="multipart/form-data")
    owner.wrap(visit, "follow-ups", {"fu-0-task": "from visit", "fu-0-due": now.day(3)})
    return ids


def test_download_has_everything_and_no_hashes(owner, app, now):
    full_family(owner, now)
    owner.upload(ids_person(owner), PDF, title="../../etc: <bad>")
    response = owner.get("/family/export")
    assert response.mimetype == "application/zip"
    archive = zipfile.ZipFile(io.BytesIO(response.data))
    data = json.loads(archive.read("data.json"))

    schema = [r[0] for r in owner.sql("SELECT name FROM sqlite_master WHERE type='table'")]
    with_family = {t for t in schema if any(c["name"] == "family_id" for c in owner.sql(f"PRAGMA table_info({t})"))}
    expected = (with_family - {"invites", "used_forms"}) | {"families"}
    assert set(data) == expected
    for table in expected:
        assert len(data[table]) == owner.value(f"SELECT COUNT(*) FROM {table}"), table
        assert f"csv/{table}.csv" in archive.namelist()
    everything = b"".join(archive.read(n) for n in archive.namelist() if n.startswith(("csv/", "data")))
    assert b"password_hash" not in everything and b"recovery_hash" not in everything
    assert b"token_hash" not in everything and b"pbkdf2" not in everything

    stored = {p.read_bytes() for p in (Path(app.config["DATA_DIR"]) / "uploads").rglob("*") if p.is_file()}
    exported = [n for n in archive.namelist() if n.startswith("reports/")]
    assert len(exported) == len(data["reports"]) == 3
    assert {archive.read(n) for n in exported} == stored
    for name in exported:
        assert name.count("/") == 2 and ".." not in name.split("/")[1]

    rows = list(csv.DictReader(io.StringIO(archive.read("csv/questions.csv").decode("utf-8-sig"))))
    assert rows[0]["answer"] == "'=SUM(1)"
    assert archive.read("csv/persons.csv").startswith(b"\xef\xbb\xbf")
    assert list((Path(app.config["DATA_DIR"]) / "tmp").iterdir()) == []


def ids_person(owner):
    return owner.value("SELECT id FROM persons ORDER BY id LIMIT 1")


def test_download_names_a_missing_file(owner, app, now):
    person = owner.add_person()
    owner.upload(person)
    next((Path(app.config["DATA_DIR"]) / "uploads").rglob("*.pdf")).unlink()
    archive = zipfile.ZipFile(io.BytesIO(owner.get("/family/export").data))
    assert "Blood test" in archive.read("MISSING.txt").decode()


def rows_of(owner, family):
    tables = ("users", "persons", "doctors", "visits", "medicines", "medicine_events", "reports", "visit_reports",
              "questions", "follow_ups", "invites", "used_forms")
    counts = {t: owner.value(f"SELECT COUNT(*) FROM {t} WHERE family_id=?", family) for t in tables}
    counts["families"] = owner.value("SELECT COUNT(*) FROM families WHERE id=?", family)
    counts["sessions"] = owner.value("SELECT COUNT(*) FROM sessions s JOIN users u ON u.id=s.user_id "
                                     "WHERE u.family_id=?", family)
    return counts


def test_delete_family_leaves_the_other_untouched(app, now):
    owner = Browser(app).signup("meera", "Kulkarni")
    other = Browser(app).signup("other", "Rao")
    full_family(other, now)
    ours = owner.value("SELECT family_id FROM users WHERE login_name='meera'")
    theirs = owner.value("SELECT family_id FROM users WHERE login_name='other'")
    full_family(owner, now)
    member = Browser(app)
    member.join(owner.invite(), "rohan")
    before = rows_of(owner, theirs)

    page = owner.page("/family/delete")
    assert "Delete the Kulkarni family file?" in page and "within 8 days" in page
    assert member.post("/family/delete", {"family_name": "Kulkarni", "password": PASSWORD}).status_code == 403
    owner.ok("/family/delete", {"family_name": "wrong", "password": PASSWORD}, status=400)
    assert rows_of(owner, ours)["persons"] == 1

    response = owner.ok("/family/delete", {"family_name": "Kulkarni", "password": PASSWORD})
    assert response.headers["Location"] == "/goodbye"
    assert "has been deleted" in owner.page("/goodbye")
    assert not any(rows_of(owner, ours).values())
    assert not (Path(app.config["DATA_DIR"]) / "uploads" / str(ours)).exists()
    assert rows_of(owner, theirs) == before and (Path(app.config["DATA_DIR"]) / "uploads" / str(theirs)).exists()
    assert member.get("/").headers["Location"] == "/welcome"
    assert owner.sql("PRAGMA foreign_key_check") == []


def test_delete_a_person_with_linked_records(owner, app, now):
    ids = full_family(owner, now)
    person = ids["person_id"]
    keep = owner.add_person("Keep")
    owner.add_visit(keep, now.day(1), doctor="Dr Keep")
    assert "Delete Aaperson's file?" in owner.page(f"/people/{person}/delete")
    owner.ok(f"/people/{person}/delete", {"name": "nope"}, status=400)
    owner.ok(f"/people/{person}/delete", {"name": "aaperson"})
    for table in ("medicines", "medicine_events", "reports", "visit_reports", "questions", "follow_ups"):
        assert owner.value(f"SELECT COUNT(*) FROM {table}") == 0, table
    assert [r[0] for r in owner.sql("SELECT name FROM doctors")] == ["Dr Keep"]
    assert not [p for p in (Path(app.config["DATA_DIR"]) / "uploads").rglob("*") if p.is_file()]
    assert owner.sql("PRAGMA foreign_key_check") == []


def test_plan_limit_on_people(make_app, now):
    app = make_app(PLANS_JSON='{"free":{"people":1,"storage_mb":5}}')
    owner = Browser(app).signup()
    owner.add_person()
    assert "Your plan covers 1 people." in owner.page("/people/new", 409)
    response = owner.ok("/people/new", {"name": "B", "adult": "1", "consent_basis": "patient_agreed",
                                        "form_key": "a" * 32}, status=409)
    assert "Your plan covers 1 people." in text(response)
    assert owner.value("SELECT COUNT(*) FROM persons") == 1


def test_unknown_plan_falls_back_to_free(owner, caplog):
    from smriticare import db
    conn = db.connect(owner.app.config["DATA_DIR"])
    conn.execute("UPDATE families SET plan='gold'")
    conn.close()
    assert "People: 0 of 5." in owner.page("/family")
    assert "unknown plan" in caplog.text


def test_adults_only_and_consent(owner, now):
    base = {"name": "Kid", "adult": "1", "consent_basis": "patient_agreed", "form_key": "b" * 32}
    for change, message in (({"birth_year": "2010"}, "only for adults"), ({"adult": ""}, "only for adults"),
                            ({"consent_basis": ""}, "Please ask them first"),
                            ({"birth_year": "1899"}, "Enter a number")):
        assert message in text(owner.ok("/people/new", {**base, **change}, status=400))
    assert owner.value("SELECT COUNT(*) FROM persons") == 0
    page = owner.page("/people/new")
    assert not re.search(r'type="radio" name="consent_basis"[^>]*checked', page)
    owner.add_person("A", birth_year="2009", consent_basis="decides_for_patient")
    owner.add_person("B")
    rows = owner.sql("SELECT consent_basis, consent_by, consent_at, consent_version FROM persons ORDER BY id")
    assert [r["consent_basis"] for r in rows] == ["decides_for_patient", "patient_agreed"]
    assert all(r["consent_by"] == "Meera" and r["consent_at"] and r["consent_version"] for r in rows)


def test_edit_person_and_contents_page(owner, now):
    person = owner.add_person()
    owner.edit(f"/people/{person}/edit", {"name": "Savitri K", "allergies": "sulfa", "sex": "female"})
    page = owner.page(f"/people/{person}")
    assert "sulfa" in page and "Visits" in page and "0 taking now" in page
    assert 'value="Savitri K"' in owner.page(f"/people/{person}/edit")
    assert "Savitri K" in owner.page("/people")


def test_doctors_match_and_merge(owner, now):
    person = owner.add_person()
    first = owner.add_visit(person, now.day(-10), doctor="Dr. Menon", specialty="diabetes", place="Lakeside")
    owner.add_visit(person, now.day(1), doctor="menon")
    assert owner.value("SELECT COUNT(*) FROM doctors") == 1
    assert owner.value("SELECT place FROM visits ORDER BY id DESC") == "Lakeside"
    third = owner.add_visit(person, now.day(2), doctor="Sudha Menon")
    ids = [r[0] for r in owner.sql("SELECT id FROM doctors ORDER BY id")]
    assert len(ids) == 2 and "Dr. Menon" in owner.page("/doctors")
    response = owner.edit(f"/doctors/{ids[1]}/edit", {"name": "Dr Menon"}, status=409)
    assert "Is this the same doctor?" in text(response)
    owner.ok(f"/doctors/{ids[1]}/edit", {"merge": str(ids[0])})
    assert owner.value("SELECT COUNT(*) FROM doctors") == 1
    assert owner.value("SELECT doctor_id FROM visits WHERE id=?", third) == ids[0]
    owner.edit(f"/doctors/{ids[0]}/edit", {"name": "Dr Sudha Menon"})
    owner.edit(f"/visits/{third}/edit", {"doctor": "new", "doctor_name": "Dr Rao", "visit_date": now.day(2)})
    assert owner.value("SELECT COUNT(*) FROM doctors") == 2
    owner.ok(f"/visits/{third}/delete")
    assert owner.value("SELECT COUNT(*) FROM doctors") == 1  # no visits, so gone
    assert first


def test_rename_family(owner):
    owner.ok("/family/rename", {"family_name": "Kulkarni-Rao"})
    assert "The Kulkarni-Rao family file" in owner.page("/family")
    owner.ok("/family/rename", {"family_name": ""}, status=400)
