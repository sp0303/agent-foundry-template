"""Uploaded reports: list, add, edit, view and delete."""
import logging
import os

from flask import Blueprint, abort, current_app, g, request, send_file

from . import clock, files, versions
from .forms import Form, form_key, new_form_key
from .text import t
from .web import go, page, person_of, saved

bp = Blueprint("reports", __name__)

KINDS = ("blood", "scan", "heart", "prescription", "hospital", "other")
log = logging.getLogger("smriticare")
REPORT_LABELS = {"title": "report.name", "report_date": "report.date", "kind": "report.type"}


def store_upload(store, upload, *, person_id: int, title: str, report_date: str, kind: str,
                 by: str, key: str, visit_id: int | None = None, after=None) -> int | None:
    """Check and keep a file, then record it: the new report's id, or None for a repeated
    form. `after` runs in the same transaction.
    Raises files.UploadError; on any failure the file is removed."""
    from .people import plan_limits
    stored, mime, size = files.save(upload, store.family_id)
    keep, report_id = False, None
    try:
        with store.tx():
            if store.use_form(key):
                used = store.one("SELECT COALESCE(SUM(size_bytes), 0) AS n FROM reports WHERE family_id=:fid")["n"]
                if used + size > plan_limits(store)["storage_mb"] * 1024 * 1024:
                    raise files.UploadError("report.error.storage", 409)
                report_id = store.insert("reports", person_id=person_id, visit_id=visit_id, title=title,
                             report_date=report_date, kind=kind, stored_name=stored, mime=mime,
                             size_bytes=size, uploaded_by=by, created_at=clock.now())
                if after:
                    after()
                keep = True
    except BaseException:
        keep = False
        raise
    finally:
        if not keep:
            files.remove(current_app.config["DATA_DIR"], store.family_id, stored)
    return report_id


def read_details(form: Form) -> dict:
    return {
        "title": form.text("title", required=True),
        "report_date": form.day("report_date", required=True, latest=clock.today()),
        "kind": form.choice("kind", KINDS, required=True),
    }


@bp.get("/people/<int:person_id>/reports")
def index(person_id):
    person = g.store.get("persons", person_id)
    reports = g.store.query(
        "SELECT r.*, v.visit_date, d.name AS doctor FROM reports r "
        "LEFT JOIN visits v ON v.id=r.visit_id AND v.family_id=r.family_id "
        "LEFT JOIN doctors d ON d.id=v.doctor_id AND d.family_id=v.family_id "
        "WHERE r.family_id=:fid AND r.person_id=:p ORDER BY r.report_date DESC, r.id DESC", {"p": person_id})
    return page("reports.html", person=person, reports=reports)


@bp.route("/people/<int:person_id>/reports/new", methods=["GET", "POST"])
def new(person_id):
    person = g.store.get("persons", person_id)
    values, errors, status = {"report_date": clock.today().isoformat()}, {}, 200
    for_slip = request.values.get("for") == "slip"  # on the way to having a prescription read
    if for_slip:
        values.update(kind="prescription", title=t("report.kind.prescription"))
    if request.method == "POST":
        values = request.form
        form = Form(request.form)
        details = read_details(form)
        if not form.errors:
            try:
                report_id = store_upload(g.store, request.files.get("file"), person_id=person_id,
                                         by=g.user["display_name"], key=form_key(request.form), **details)
                report = g.store.find("reports", report_id) if for_slip and report_id else None
                from .slip import can_read  # here: slip leads back to this module through wrapup
                if report and can_read(report):
                    return go("slip.check", report_id=report_id)
                message = ("flash.slip_pdf" if report and report["mime"] == "application/pdf"
                           else "flash.report_saved")
                return saved(message, "reports.index", person_id=person_id)
            except files.UploadError as error:
                errors, status = {"file": t(error.key)}, error.status
        else:
            errors, status = form.errors, 400
            if request.files.get("file") and request.files["file"].filename:
                errors.setdefault("file", t("report.error.choose_again"))
    return page("report_form.html", status, person=person, report=None, values=values, errors=errors,
                kinds=KINDS, form_key=new_form_key(), today=clock.today().isoformat(), for_slip=for_slip)


@bp.route("/reports/<int:report_id>/edit", methods=["GET", "POST"])
def edit(report_id):
    report = g.store.get("reports", report_id)
    values, errors, conflict = dict(report), {}, None
    base = versions.snapshot({key: report[key] for key in REPORT_LABELS})
    if request.method == "POST":
        values, base = request.form, request.form.get("base", base)
        form = Form(request.form)
        details = read_details(form)
        if not form.errors:
            with g.store.tx():
                report = g.store.get("reports", report_id)
                conflict = versions.check(
                    g.store, "reports", report_id, {key: report[key] for key in REPORT_LABELS}, details,
                    request.form, REPORT_LABELS,
                    lambda key, value: t(f"report.kind.{value}") if key == "kind" and value else value)
                if conflict is None:
                    g.store.update("reports", report_id, **details)
                    versions.touch(g.store, "reports", report_id)
            if conflict is None:
                return saved("flash.saved", "reports.index", person_id=report["person_id"])
            values, base = conflict["values"], conflict["base"]
        errors = form.errors
    return page("report_form.html", 409 if conflict else 400 if errors else 200, person=person_of(report),
                report=report, values=values, errors=errors, conflict=conflict, base=base, kinds=KINDS,
                form_key=new_form_key(), today=clock.today().isoformat())


@bp.get("/reports/<int:report_id>/file")
def file(report_id):
    report = g.store.get("reports", report_id)
    path = files.path_for(current_app.config["DATA_DIR"], g.store.family_id, report["stored_name"])
    if not os.path.isfile(path):
        log.warning("a report file is missing for family %s, report %s", g.store.family_id, report_id)
        abort(404)
    response = send_file(path, mimetype=report["mime"], as_attachment=request.args.get("download") == "1",
                         download_name=files.file_name(report["title"], report["stored_name"]),
                         conditional=False, etag=False)
    # A stricter policy would stop the browser's own PDF viewer.
    response.headers["Content-Security-Policy"] = (
        "frame-ancestors 'none'" if report["mime"] == "application/pdf"
        else "default-src 'none'; frame-ancestors 'none'")
    return response


@bp.post("/reports/<int:report_id>/delete")
def delete(report_id):
    report = g.store.get("reports", report_id)
    with g.store.tx():
        g.store.delete("reports", report_id)
    files.remove(current_app.config["DATA_DIR"], g.store.family_id, report["stored_name"])
    return saved("flash.report_deleted", "reports.index", person_id=report["person_id"])


