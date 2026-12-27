"""Rules for what the assistant may read and do."""

from .text.en import APP_NAME

BASE = "base.html"
PHOTO = True

START = {
    "home": "/",
    "people": "/people",
    "doctors": "/doctors",
    "follow_ups": "/follow-ups",
    "family": "/family",
}

PAGES = {
    "home.home",
    "people.index",
    "people.new",
    "people.show",
    "people.edit",
    "people.delete",
    "medicines.index",
    "medicines.new",
    "medicines.show",
    "medicines.change_page",
    "medicines.stop_page",
    "medicines.correct_page",
    "doctors.index",
    "doctors.edit",
    "visits.index",
    "visits.new",
    "visits.show",
    "visits.edit",
    "visits.brief",
    "wrapup.index",
    "reports.index",
    "reports.new",
    "reports.edit",
    "questions.index",
    "follow_ups.index",
    "follow_ups.edit",
    "family.index",
}

# "now" only for a question for the doctor, a follow-up, and its done/undone.
# Everything involving medicines, doses, visits, reports, people, doctors,
# stopping, deleting, editing existing items, or inviting asks first.
ACTIONS = {
    "people.new": "ask",
    "people.edit": "ask",
    "people.delete": "ask",

    "medicines.new": "ask",
    "medicines.change_page": "ask",
    "medicines.stop_page": "ask",
    "medicines.correct_page": "ask",
    "medicines.undo_stop_post": "ask",
    "medicines.void_post": "ask",
    "medicines.stock_post": "ask",

    "doctors.edit": "ask",

    "visits.new": "ask",
    "visits.edit": "ask",
    "visits.choose_reports": "ask",
    "visits.delete": "ask",
    "visits.reopen": "ask",

    "wrapup.part_photo": "ask",
    "wrapup.part_said": "ask",
    "wrapup.part_medicines": "ask",
    "wrapup.part_answers": "ask",
    "wrapup.part_follow_ups": "ask",
    "wrapup.part_next": "ask",
    "wrapup.finish": "ask",

    "reports.new": "ask",
    "reports.edit": "ask",
    "reports.delete": "ask",

    "questions.index": "now",
    "questions.edit": "ask",
    "questions.delete": "ask",

    "follow_ups.add": "now",
    "follow_ups.edit": "ask",
    "follow_ups.done": "now",
    "follow_ups.undone": "now",
    "follow_ups.delete": "ask",

    "family.invite": "ask",
    "family.withdraw": "ask",
}

NOT_ALLOWED = {
    "static",
    "healthz",
    "public.welcome",
    "public.sample",
    "public.privacy",
    "public.goodbye",
    "auth.signup",
    "auth.signup_finish",
    "auth.login",
    "auth.logout",
    "auth.recover",
    "auth.join",
    "auth.join_finish",
    "auth.account",
    "auth.password",
    "auth.recovery_code",
    "start.start",
    "start.person",
    "start.visit",
    "start.medicines_step",
    "start.question",
    "reports.file",
    "visits.calendar_file",
    "follow_ups.calendar_file",
    "family.rename",
    "family.remove",
    "family.reset_password",
    "family.export",
    "family.delete",
    "slip.consent",
    "slip.off",
    "slip.read",
    "slip.check",
    "slip.discard",
    "helper.page",
    "helper.agree",
    "helper.say",
    "helper.confirm",
    "helper.speak",
    "helper.live_start",
    "helper.live_act",
    "helper.live_end",
    "helper.clear",
    "admin.index",
    "admin.owner",
    "admin.ai",
    "admin.log",
    "admin.enter",
    "admin.leave",
    "admin.block",
    "admin.unblock",
    "admin.move_member",
    "admin.make_owner",
}

ABOUT = (
    f"{APP_NAME} is a family's doctor-visit file. A family keeps care profiles "
    "(called people), each person's medicines and doses (morning, afternoon, "
    "night or other schedule), doctors, visits, briefs, after-visit wrap-ups, "
    "reports and prescription photos, questions for the doctor, and follow-up "
    "tasks. Family members can be invited to help keep the file.\n\n"
    "Important limits:\n"
    f"- 'Book an appointment' only means saving the visit record inside {APP_NAME}. "
    "It never calls, emails or contacts any hospital, clinic or doctor.\n"
    "- You can add questions for the doctor, add follow-ups, and mark follow-ups "
    "done or undone straight away.\n"
    "- Adding, changing, correcting, stopping, voiding or deleting medicines, doses, "
    "stock counts, visits, wrap-up notes, reports, people, doctors or invites must "
    "be confirmed by the user on the card first.\n"
    "- Never give medical advice, never suggest changing or stopping a medicine, "
    "and never guess a medicine name, strength, dose, date or doctor name."
)


def _clean(value) -> str:
    return ("" if value is None else str(value)).strip()


def _safe_day(value: str | None) -> str:
    raw = _clean(value)
    if not raw:
        return ""
    try:
        from . import fmt
        return fmt.day(raw)
    except Exception:
        return raw


def _times_text(pattern: str | None, units_milli: int | None = None) -> str:
    import re
    raw = _clean(pattern)
    if raw:
        if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?-[0-9]+(?:\.[0-9]+)?-[0-9]+(?:\.[0-9]+)?", raw):
            parts = []
            for slot, amount in zip(("morning", "afternoon", "night"), raw.split("-")):
                if amount not in ("0", "0.0", "0.00", "0.000", ""):
                    parts.append(f"{slot} {amount}")
            return ", ".join(parts)
        return raw
    if units_milli:
        from . import fmt
        return f"{fmt.milli(units_milli)} a day"
    return ""


def _medicine_detail(name: str, strength: str, pattern: str | None, units_milli: int | None = None) -> str:
    parts = [p for p in (_clean(name), _clean(strength), _times_text(pattern, units_milli)) if p]
    return ", ".join(parts)


def _pattern_from_values(values: dict) -> str:
    other = _clean(values.get("other"))
    if other:
        return other
    slots = [_clean(values.get(s)) or "0" for s in ("morning", "afternoon", "night")]
    if any(v not in ("0", "0.0", "0.00", "0.000") for v in slots):
        return "-".join(slots)
    return ""


def _visit_line(store, visit_id) -> str:
    visit = store.find("visits", visit_id)
    if visit is None:
        return ""
    person = store.find("persons", visit["person_id"])
    if person is None:
        return ""
    doctor = store.find("doctors", visit["doctor_id"])
    detail = []
    if doctor is not None and _clean(doctor["name"]):
        detail.append(f"visit to {_clean(doctor['name'])}")
    else:
        detail.append("visit")
    when = _safe_day(visit["visit_date"])
    if when:
        detail.append(when)
    return f"{person['name']}: {', '.join(detail)}"


def _medicine_line(store, medicine_id) -> str:
    medicine = store.find("medicines", medicine_id)
    if medicine is None:
        return ""
    person = store.find("persons", medicine["person_id"])
    if person is None:
        return ""
    detail = _medicine_detail(medicine["name"], medicine["strength"], medicine["pattern"], medicine["units_milli"])
    return f"{person['name']}: {detail}" if detail else person["name"]


def _report_line(store, report_id) -> str:
    report = store.find("reports", report_id)
    if report is None:
        return ""
    person = store.find("persons", report["person_id"])
    if person is None:
        return ""
    parts = [p for p in (_clean(report["title"]), _safe_day(report["report_date"])) if p]
    return f"{person['name']}: {', '.join(parts)}" if parts else f"{person['name']}: report"


def _question_line(store, question_id) -> str:
    question = store.find("questions", question_id)
    if question is None:
        return ""
    person = store.find("persons", question["person_id"])
    if person is None:
        return ""
    text = _clean(question["text"])
    if len(text) > 80:
        text = text[:77].rstrip() + "..."
    return f"{person['name']}: question: {text}" if text else f"{person['name']}: question"


def _follow_up_line(store, follow_up_id) -> str:
    follow_up = store.find("follow_ups", follow_up_id)
    if follow_up is None:
        return ""
    person = store.find("persons", follow_up["person_id"])
    if person is None:
        return ""
    parts = []
    if _clean(follow_up["task"]):
        parts.append(_clean(follow_up["task"]))
    when = _safe_day(follow_up["due_date"])
    if when:
        parts.append(f"by {when}")
    return f"{person['name']}: {', '.join(parts)}" if parts else f"{person['name']}: follow-up"


def target(path: str, values: dict | None = None) -> str:
    """Return one plain line naming exactly what an 'ask' form touches, read from
    the signed-in person's own store. Returns '' if unknown or not theirs."""
    from flask import current_app, g
    from werkzeug.exceptions import HTTPException

    store = g.get("store")
    if store is None or not path:
        return ""
    values = values if isinstance(values, dict) else {}
    clean_path = str(path).split("?", 1)[0]
    try:
        endpoint, args = current_app.url_map.bind("").match(clean_path, method="POST")
    except (HTTPException, RuntimeError, ValueError):
        return ""

    if endpoint == "people.new":
        name = _clean(values.get("name"))
        return f"New person: {name}" if name else ""
    if endpoint == "people.edit":
        person = store.find("persons", args.get("person_id"))
        return _clean(person["name"]) if person is not None else ""
    if endpoint == "people.delete":
        person = store.find("persons", args.get("person_id"))
        return f"{person['name']}'s file" if person is not None else ""

    if endpoint == "medicines.new":
        person = store.find("persons", args.get("person_id"))
        if person is None:
            return ""
        detail = _medicine_detail(
            values.get("name"),
            values.get("strength"),
            _pattern_from_values(values),
        )
        return f"{person['name']}: {detail}" if detail else f"{person['name']}: new medicine"
    if endpoint in (
        "medicines.change_page",
        "medicines.stop_page",
        "medicines.correct_page",
        "medicines.undo_stop_post",
        "medicines.void_post",
        "medicines.stock_post",
    ):
        return _medicine_line(store, args.get("medicine_id"))

    if endpoint == "doctors.edit":
        doctor = store.find("doctors", args.get("doctor_id"))
        return _clean(doctor["name"]) if doctor is not None else ""

    if endpoint == "visits.new":
        person = store.find("persons", args.get("person_id"))
        if person is None:
            return ""
        doc_choice = _clean(values.get("doctor"))
        doc_name = ""
        if doc_choice and doc_choice != "new":
            doctor = store.find("doctors", doc_choice)
            if doctor is None:
                return ""
            doc_name = _clean(doctor["name"])
        else:
            doc_name = _clean(values.get("doctor_name"))
        parts = [f"visit to {doc_name}" if doc_name else "visit"]
        when = _safe_day(values.get("visit_date"))
        if when:
            parts.append(when)
        return f"{person['name']}: {', '.join(parts)}"

    if endpoint in (
        "visits.edit",
        "visits.choose_reports",
        "visits.delete",
        "visits.reopen",
        "wrapup.part_photo",
        "wrapup.part_said",
        "wrapup.part_medicines",
        "wrapup.part_answers",
        "wrapup.part_follow_ups",
        "wrapup.part_next",
        "wrapup.finish",
    ):
        return _visit_line(store, args.get("visit_id"))

    if endpoint == "reports.new":
        person = store.find("persons", args.get("person_id"))
        if person is None:
            return ""
        parts = [p for p in (_clean(values.get("title")), _safe_day(values.get("report_date"))) if p]
        return f"{person['name']}: {', '.join(parts)}" if parts else f"{person['name']}: new report"
    if endpoint in ("reports.edit", "reports.delete"):
        return _report_line(store, args.get("report_id"))

    if endpoint in ("questions.edit", "questions.delete"):
        return _question_line(store, args.get("question_id"))

    if endpoint in ("follow_ups.edit", "follow_ups.delete"):
        return _follow_up_line(store, args.get("follow_up_id"))

    if endpoint == "family.invite":
        family = store.family()
        return f"{family['name']} family: invite link" if family is not None else ""
    if endpoint == "family.withdraw":
        invite = store.find("invites", args.get("invite_id"))
        if invite is None:
            return ""
        family = store.family()
        return f"{family['name']} family: invite" if family is not None else ""

    return ""
