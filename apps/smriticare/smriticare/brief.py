"""What goes on the brief and the wrap-up summary (architecture.md 5.2, 5.4, 5.6).

The functions at the top are pure: medicine history in, entries out. `build_brief` is
the only source for the brief; the page and `brief_text` both render its result."""
from datetime import date

from . import clock
from .fmt import day, dose, dose_screen, fraction, join_names, milli, time_of_day
from .text import t

VALUES = ("strength", "pattern", "units_milli")


# --- pure functions ---------------------------------------------------------

def _correct(entries: list, old: dict, new: dict) -> None:
    """A correction is not a change. Put each corrected field into the earlier entries, back
    to the last real change of that same field, so that only real changes show."""
    for fields in (("strength",), ("pattern", "units_milli")):
        fixed = {key: new[key] for key in fields}
        if all(old[key] == new[key] for key in fields):
            continue
        for entry in reversed(entries):
            frm, to = entry["frm"], entry["to"]
            real = entry["kind"] == "changed" and any(frm[key] != to[key] for key in fields)
            if to is not None:
                entry["to"] = {**to, **fixed}
            if real:
                break
            if frm is not None:
                entry["frm"] = {**frm, **fixed}


def timeline(medicines: list, events: list) -> list:
    """Replay each medicine that was not entered by mistake, in event order."""
    out = []
    by_medicine: dict = {}
    for event in sorted(events, key=lambda e: e["id"]):
        by_medicine.setdefault(event["medicine_id"], []).append(event)
    for medicine in medicines:
        if medicine["status"] == "void":
            continue
        entries, current = [], None
        for event in by_medicine.get(medicine["id"], []):
            values = {key: event[key] for key in VALUES}
            base = {"medicine_id": medicine["id"], "name": medicine["name"],
                    "purpose": medicine["purpose"], "visit_id": event["visit_id"],
                    "reason": event["reason"], "seq": event["id"]}
            kind = event["kind"]
            if kind == "started":
                entries.append({**base, "kind": kind, "date": medicine["start_date"],
                                "frm": None, "to": values})
                current = values
            elif kind == "changed":
                entries.append({**base, "kind": kind, "date": event["event_date"],
                                "frm": current, "to": values})
                current = values
            elif kind == "corrected":
                _correct(entries, current or values, values)
                current = values
            elif kind == "stopped":
                entries.append({**base, "kind": kind, "date": event["event_date"],
                                "frm": current, "to": None})
            elif kind == "stop_undone":
                for index in range(len(entries) - 1, -1, -1):
                    if entries[index]["kind"] == "stopped":
                        del entries[index]
                        break
        out.extend(e for e in entries if not (e["kind"] == "changed" and e["frm"] == e["to"]))
    return out


def _order(visit) -> tuple:
    return (visit["visit_date"], visit["visit_time"] or "00:00", visit["id"])


def compared(completed: list, doctor_id: int) -> tuple:
    """The completed visit that changes are counted from, and on what basis."""
    same = [v for v in completed if v["doctor_id"] == doctor_id]
    if same:
        return max(same, key=_order), "same_doctor"
    if completed:
        return max(completed, key=_order), "other_doctor"
    return None, "none"


def kept(entries: list, visit, basis: str) -> list:
    """Entries to list since `visit`, newest first."""
    if visit is None:
        return []

    def wanted(entry):
        if entry["visit_id"] == visit["id"]:
            return basis == "other_doctor"  # the same doctor already knows
        return entry["date"] is not None and entry["date"] >= visit["visit_date"]

    return sorted(filter(wanted, entries), key=lambda e: (e["date"] or "", e["seq"]), reverse=True)


def unanswered(completed: list, visit) -> list:
    """Completed visits on or after `visit` whose medicine changes were never added."""
    if visit is None:
        return []
    late = [v for v in completed
            if not v["medicines_reviewed"] and v["visit_date"] >= visit["visit_date"]]
    return sorted(late, key=_order)


# --- wording ----------------------------------------------------------------

# WhatsApp formats with * _ ~ and `. Look-alikes keep "2*500 mg" and "1~2" readable.
LOOK_ALIKE = str.maketrans("*_~`", "\u2217\u02cd\u223c\u02cb")


def plain(value: str | None) -> str:
    """User text for a WhatsApp message: no character dropped, none read as formatting."""
    return (value or "").translate(LOOK_ALIKE)


def title_of(name: str, strength: str | None) -> str:
    return f"{name} {strength}" if strength else name


def describe(entry: dict, fractions: bool = False) -> dict:
    """The words for one change: verb, what changed, when and why.
    When `fractions=True`, only the dose is converted (never name or strength)."""
    kind, name, frm, to = entry["kind"], entry["name"], entry["frm"] or {}, entry["to"] or {}
    show = dose_screen if fractions else dose
    if kind == "started":
        what = title_of(name, to.get("strength"))
        if show(to):
            what = f"{what}, {show(to)}"
    elif kind == "stopped":
        what = title_of(name, frm.get("strength"))
    else:
        what = _difference(name, frm, to, fractions=fractions)
    reason = entry.get("reason")
    note = t("change.reason", reason=reason) if reason else None
    if kind == "started" and not note and entry.get("purpose"):
        note = t("change.purpose", purpose=entry["purpose"])
    return {"kind": kind, "verb": t(f"change.{kind}"), "what": what,
            "date": day(entry.get("date")), "note": note}


def _difference(name: str, frm: dict, to: dict, fractions: bool = False) -> str:
    none = t("dose.unknown")
    strength_changed = frm.get("strength") != to.get("strength")
    raw_old, raw_new = dose(frm) or none, dose(to) or none
    dose_changed = dose(frm) != dose(to)
    old_strength, new_strength = frm.get("strength") or none, to.get("strength") or none
    if fractions:
        old_dose, new_dose = dose_screen(frm) or none, dose_screen(to) or none
        if dose_changed and old_dose == new_dose:
            old_dose, new_dose = raw_old, raw_new
    else:
        old_dose, new_dose = raw_old, raw_new
    if strength_changed and dose_changed:
        return t("change.both", name=name, old=f"{old_strength}, {old_dose}",
                 new=f"{new_strength}, {new_dose}")
    if strength_changed:
        return t("change.both", name=name, old=old_strength, new=new_strength)
    label = title_of(name, to.get("strength"))
    if not dose_changed:  # same pattern, different units per day
        old_units, new_units = frm.get("units_milli"), to.get("units_milli")
        old_u = fraction(milli(old_units)) if fractions else milli(old_units)
        new_u = fraction(milli(new_units)) if fractions else milli(new_units)
        if fractions and old_u == new_u:
            old_u, new_u = milli(old_units), milli(new_units)
        old_dose = t("dose.per_day", units=old_u) if old_units else none
        new_dose = t("dose.per_day", units=new_u) if new_units else none
    return t("change.dose", name=label, old=old_dose, new=new_dose)


def change_line(change: dict, sep: str = ", ") -> str:
    line = f"{change['verb']} {change['what']}{sep}{change['date']}"
    if change["note"]:
        line = f"{line}. {change['note']}"
    return line


# --- reading the family's records ------------------------------------------

def person_history(store, person_id: int) -> tuple[list, list]:
    medicines = store.query("SELECT * FROM medicines WHERE family_id=:fid AND person_id=:p ORDER BY id",
                            {"p": person_id})
    events = store.query(
        "SELECT e.* FROM medicine_events e JOIN medicines m ON m.id=e.medicine_id AND m.family_id=e.family_id "
        "WHERE e.family_id=:fid AND m.person_id=:p ORDER BY e.id", {"p": person_id})
    return medicines, events


def completed_visits(store, person_id: int) -> list:
    return store.query(
        "SELECT v.*, d.name AS doctor FROM visits v JOIN doctors d ON d.id=v.doctor_id AND d.family_id=v.family_id "
        "WHERE v.family_id=:fid AND v.person_id=:p AND v.status='completed'", {"p": person_id})


def chosen_reports(store, visit_id: int) -> list:
    return store.query(
        "SELECT r.* FROM visit_reports c JOIN reports r ON r.id=c.report_id AND r.family_id=c.family_id "
        "WHERE c.family_id=:fid AND c.visit_id=:v ORDER BY r.report_date DESC, r.id DESC", {"v": visit_id})


def open_questions(store, person_id: int) -> list:
    return store.query("SELECT * FROM questions WHERE family_id=:fid AND person_id=:p AND answered_at IS NULL "
                       "ORDER BY created_at, id", {"p": person_id})


def age_in(person, year: int) -> int | None:
    return year - person["birth_year"] if person["birth_year"] else None


def build_brief(store, visit) -> dict:
    person = store.get("persons", visit["person_id"])
    doctor = store.get("doctors", visit["doctor_id"])
    completed = [v for v in completed_visits(store, person["id"]) if v["id"] != visit["id"]]
    since, basis = compared(completed, visit["doctor_id"])
    medicines, events = person_history(store, person["id"])
    entries = kept(timeline(medicines, events), since, basis)
    tags: dict = {}
    for entry in entries:
        if entry["kind"] == "started":
            tags[entry["medicine_id"]] = "started"
        elif entry["kind"] == "changed":
            tags.setdefault(entry["medicine_id"], "changed")
    return {
        "person": dict(person),
        "age": age_in(person, date.fromisoformat(visit["visit_date"]).year),
        "visit": {**dict(visit), "doctor": doctor["name"]},
        "basis": basis,
        "since": dict(since) if since else None,
        "changes": [describe(entry) for entry in entries],
        "changes_display": [describe(entry, fractions=True) for entry in entries],
        "warning": _warning(unanswered(completed, since)),
        "medicines": [{**dict(m), "tag": tags.get(m["id"])} for m in medicines if m["status"] == "current"],
        "questions": [dict(q) for q in open_questions(store, person["id"])],
        "reports": [dict(r) for r in chosen_reports(store, visit["id"])],
        "prepared": clock.now(),
    }


def _warning(visits: list) -> str | None:
    if not visits:
        return None
    dates = list(dict.fromkeys(day(v["visit_date"]) for v in visits))
    key = "brief.warning.one" if len(dates) == 1 else "brief.warning.other"
    return t(key, dates=join_names(dates))


def since_line(brief: dict) -> str:
    since = brief["since"]
    if brief["basis"] == "none":
        return t("brief.no_earlier_visit")
    if brief["basis"] == "same_doctor":
        return t("brief.last_visit", date=day(since["visit_date"]), doctor=since["doctor"])
    return t("brief.first_to_doctor", doctor=brief["visit"]["doctor"], other=since["doctor"],
             date=day(since["visit_date"]))


def who_line(brief: dict) -> str:
    person = brief["person"]
    parts = []
    if brief["age"] is not None:
        parts.append(t("brief.age", age=brief["age"]))
    if person["sex"]:
        parts.append(t(f"sex.{person['sex']}").lower())
    line = ", ".join(parts)
    if person["birth_year"]:
        line = f"{line} ({t('brief.born', year=person['birth_year'])})"
    if person["blood_group"]:
        group = t("brief.blood_group", group=person["blood_group"])
        line = f"{line}, {group}" if line else group
    return line[:1].upper() + line[1:]


def brief_text(brief: dict, sample_url: str) -> str:
    person, visit = brief["person"], brief["visit"]
    out = [f"*{plain(person['name'])}*"]
    if who_line(brief):
        out.append(who_line(brief))
    doctor = t("brief.for_doctor", doctor=plain(visit["doctor"]))
    out.append(", ".join(filter(None, (doctor, plain(visit["specialty"])))))
    out.append(", ".join(filter(None, (day(visit["visit_date"], weekday=True),
                                       time_of_day(visit["visit_time"]), plain(visit["place"])))))
    if visit["reason"]:
        out.append(t("brief.reason_line", reason=plain(visit["reason"])))
    allergies = plain(person["allergies"]) or t("common.not_recorded")
    out += ["", f"*{t('brief.allergies_line', allergies=allergies)}*"]
    if person["conditions"]:
        out.append(t("brief.conditions_line", conditions=plain(person["conditions"])))

    out += ["", f"*{t('brief.changed')}*"]
    if brief["warning"]:
        out.append(brief["warning"])
    out.append(plain(since_line(brief)))
    if brief["basis"] != "none":
        if brief["changes"]:
            out += [f"- {plain(change_line(c))}" for c in brief["changes"]]
        else:
            out.append(t("brief.no_changes", date=day(brief["since"]["visit_date"])))

    if visit["tell_doctor"]:
        out += ["", f"*{t('brief.tell')}*", plain(visit["tell_doctor"])]

    if brief["medicines"]:
        out += ["", f"*{t('brief.taking_text')}*"]
        for number, medicine in enumerate(brief["medicines"], 1):
            line = (f"{number}. {plain(title_of(medicine['name'], medicine['strength']))}: "
                    f"{plain(dose(medicine) or t('dose.not_recorded'))}")
            if medicine["purpose"]:
                line += f", {plain(medicine['purpose'])}"
            out.append(line)
    else:
        out += ["", t("brief.no_medicines")]

    if brief["questions"]:
        out += ["", f"*{t('brief.questions')}*"]
        out += [f"{n}. {plain(q['text'])}" for n, q in enumerate(brief["questions"], 1)]
    if brief["reports"]:
        out += ["", f"*{t('brief.reports')}*"]
        out += [f"- {plain(r['title'])}, {day(r['report_date'])}" for r in brief["reports"]]

    out += ["", t("brief.footer_text", date=day(clock.local(brief["prepared"]).date().isoformat())),
            t("brief.made_with", url=sample_url)]
    return "\n".join(out)


def build_summary(store, visit) -> dict:
    person = store.get("persons", visit["person_id"])
    doctor = store.get("doctors", visit["doctor_id"])
    medicines, events = person_history(store, person["id"])
    changes = sorted((e for e in timeline(medicines, events) if e["visit_id"] == visit["id"]),
                     key=lambda e: e["seq"])
    params = {"v": visit["id"]}
    return {
        "person": dict(person),
        "visit": {**dict(visit), "doctor": doctor["name"]},
        "said": visit["doctor_said"],
        "reviewed": bool(visit["medicines_reviewed"]),
        "changes": [describe(e) for e in changes],
        "changes_display": [describe(e, fractions=True) for e in changes],
        "answers": store.query("SELECT * FROM questions WHERE family_id=:fid AND answered_visit_id=:v "
                               "ORDER BY created_at, id", params),
        "follow_ups": store.query("SELECT * FROM follow_ups WHERE family_id=:fid AND visit_id=:v "
                                  "ORDER BY due_date, id", params),
        "next_visit": store.one(
            "SELECT v.*, d.name AS doctor FROM visits v JOIN doctors d ON d.id=v.doctor_id AND d.family_id=v.family_id "
            "WHERE v.family_id=:fid AND v.person_id=:p AND v.status='planned' AND v.id<>:v AND v.visit_date>=:today "
            "ORDER BY v.visit_date, v.visit_time, v.id LIMIT 1",
            {"p": person["id"], "v": visit["id"], "today": clock.today().isoformat()}),
        "photos": store.query("SELECT * FROM reports WHERE family_id=:fid AND visit_id=:v ORDER BY id", params),
    }


def next_visit_line(visit) -> str:
    return ", ".join(filter(None, (day(visit["visit_date"], weekday=True),
                                   time_of_day(visit["visit_time"]), plain(visit["doctor"]))))


def summary_text(summary: dict) -> str:
    person, visit = summary["person"], summary["visit"]
    out = [f"*{t('wrap.text.title', person=plain(person['name']), doctor=plain(visit['doctor']))}*",
           ", ".join(filter(None, (day(visit["visit_date"], weekday=True), plain(visit["specialty"]),
                                   plain(visit["place"])))),
           "", f"*{t('wrap.said')}*", plain(summary["said"]) or t("wrap.not_added"),
           "", f"*{t('wrap.medicines')}*"]
    if summary["changes"]:
        for change in summary["changes"]:
            line = f"- {change['verb']} {change['what']}, {change['date']}"
            if change["note"]:
                line += f". {change['note']}"
            out.append(plain(line))
    else:
        out.append(t("wrap.no_changes") if summary["reviewed"] else t("wrap.not_added"))
    if summary["answers"]:
        out += ["", f"*{t('wrap.answers')}*"]
        for question in summary["answers"]:
            out += [t("wrap.text.question", text=plain(question["text"])),
                    t("wrap.text.answer", text=plain(question["answer"]))]
    if summary["follow_ups"]:
        out += ["", f"*{t('wrap.next_steps')}*"]
        out += ["- " + t("wrap.text.follow_up", who=plain(f["owner_name"]), task=plain(f["task"]),
                         date=day(f["due_date"])) for f in summary["follow_ups"]]
    if summary["next_visit"]:
        out += ["", f"*{t('wrap.next_visit')}*", next_visit_line(summary["next_visit"])]
    out += ["", t("wrap.text.footer")]
    if summary["photos"]:
        out.append(t("wrap.text.photo"))
    return "\n".join(out)


