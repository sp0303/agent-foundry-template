"""Uploads (A8, plan storage, disk floor, serving)."""
import io

import pytest

from conftest import JPG, PDF, PNG, Browser, text

TEN_MB = 10 * 1024 * 1024


def left_on_disk(app):
    from pathlib import Path
    root = Path(app.config["DATA_DIR"])
    return [p for folder in ("uploads", "tmp") for p in (root / folder).rglob("*") if p.is_file()]


@pytest.mark.parametrize("content, message", [
    (b"<!doctype html><script>alert(1)</script>", "only keep PDF, JPG or PNG"),
    (PDF + b"x" * (11 * 1024 * 1024), "too big"),
    (PDF + b"x" * (TEN_MB + 1 - len(PDF)), "too big"),
    (b"", "empty")])
@pytest.mark.parametrize("through_wrap_up", [False, True])
def test_refused_files_leave_nothing(owner, app, now, content, message, through_wrap_up):
    person = owner.add_person()
    if through_wrap_up:
        visit = owner.add_visit(person, now.day())
        response = owner.wrap(visit, "photo", {"photo": (io.BytesIO(content), "scan.pdf")}, status=400,
                              content_type="multipart/form-data")
        assert owner.value("SELECT status FROM visits") == "planned"
    else:
        response = owner.upload(person, content, status=400)
    assert message in text(response) and "Nothing was saved" in text(response)
    assert owner.value("SELECT COUNT(*) FROM reports") == 0
    assert left_on_disk(app) == []


def test_exactly_ten_mebibytes_is_accepted(owner, app):
    person = owner.add_person()
    owner.upload(person, PDF + b"x" * (TEN_MB - len(PDF)))
    assert owner.value("SELECT size_bytes FROM reports") == TEN_MB
    assert len(left_on_disk(app)) == 1


@pytest.mark.parametrize("content, mime, extension", [
    (PDF, "application/pdf", "pdf"), (JPG, "image/jpeg", "jpg"), (PNG, "image/png", "png")])
def test_view_and_download(owner, content, mime, extension):
    person = owner.add_person()
    owner.upload(person, content, title='A/B: "c" रिपोर्ट')
    report = owner.value("SELECT id FROM reports")
    shown = owner.get(f"/reports/{report}/file")
    assert shown.data == content and shown.mimetype == mime
    assert shown.headers["Content-Disposition"].startswith("inline")
    assert shown.headers["Cache-Control"] == "private, no-store"
    assert shown.headers["X-Content-Type-Options"] == "nosniff"
    policy = shown.headers["Content-Security-Policy"]
    assert policy == ("frame-ancestors 'none'" if extension == "pdf"
                      else "default-src 'none'; frame-ancestors 'none'")
    down = owner.get(f"/reports/{report}/file?download=1")
    assert down.headers["Content-Disposition"].startswith("attachment")
    assert f".{extension}" in down.headers["Content-Disposition"]


def test_details_are_required_and_the_file_is_asked_for_again(owner, app):
    person = owner.add_person()
    response = owner.upload(person, title="", status=400, date="2027-02-01", kind="nonsense")
    body = text(response)
    for message in ("Please fill this in.", "cannot be in the future", "Please choose one.",
                    "Please choose the file again."):
        assert message in body
    assert left_on_disk(app) == []


def test_storage_limit(make_app, now):
    app = make_app(PLANS_JSON='{"free":{"people":5,"storage_mb":1}}')
    owner = Browser(app).signup()
    person = owner.add_person()
    owner.upload(person, PDF + b"x" * 700_000)
    response = owner.upload(person, PDF + b"x" * 700_000, status=409)
    assert "storage is full" in text(response)
    assert owner.value("SELECT COUNT(*) FROM reports") == 1 and len(left_on_disk(app)) == 1


def test_disk_floor(make_app, now):
    app = make_app(MIN_FREE_MB=10**8)
    owner = Browser(app).signup()
    response = owner.upload(owner.add_person(), status=507)
    assert "short of space" in text(response) and left_on_disk(app) == []


def test_the_same_form_twice_keeps_one_file(owner, app):
    person = owner.add_person()
    for _ in range(2):
        owner.upload(person, form_key="f" * 32)
    assert owner.value("SELECT COUNT(*) FROM reports") == 1 and len(left_on_disk(app)) == 1


def test_edit_delete_and_missing_file(owner, app, caplog):
    person = owner.add_person()
    owner.upload(person)
    report = owner.value("SELECT id FROM reports")
    owner.page(f"/reports/{report}/edit")
    owner.edit(f"/reports/{report}/edit", {"title": "Renamed", "report_date": "2027-01-02", "kind": "scan"})
    assert "Renamed" in owner.page(f"/people/{person}/reports")
    left_on_disk(app)[0].unlink()
    assert owner.get(f"/reports/{report}/file").status_code == 404
    assert "missing" in caplog.text
    owner.upload(person)
    second = owner.value("SELECT MAX(id) FROM reports")
    owner.ok(f"/reports/{second}/delete")
    assert left_on_disk(app) == [] and owner.value("SELECT COUNT(*) FROM reports") == 1
