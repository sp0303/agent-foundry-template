"""The confirm screen: a person checks each line of a draft against the photo, and only what
they tick is saved, through the same functions typed entry uses (docs/task-ai.md)."""
import json

from flask import abort, g

from . import clock, medicines
from .brief import person_history
from .doctors import name_key
from .fmt import dose, milli
from .forms import LONG, Form, FormError, clean, parse_milli, row_id
from .text import t
from .visits import add_visit, read_doctor
from .wrapup import _complete, said_hash

DOSE = (*medicines.SLOTS, "other", "units")
ROW_FIELDS = ("name", "strength", *DOSE, "duration", "start_date", "choice", "why", "date")


# --- the draft as a form ----------------------------------------------------

def initial_row(drafted: dict) -> dict:
    """What the form shows before anyone touches it: nothing ticked or chosen."""
    values = dict.fromkeys(ROW_FIELDS, "")
    values.update(medicines.slots(drafted["pattern"]))
    for field in ("name", "strength", "duration"):
        values[field] = drafted[field] or ""
    try:
        total = medicines.pattern_units(drafted["pattern"])
    except ValueError:
        total = None
    values["units"] = milli(total) if total else ""
    return _blank_zeros(values)


def posted_row(data, i: int) -> dict:
    return _blank_zeros({field: clean(data.get(f"slip-{i}-{field}")) or "" for field in ROW_FIELDS})


def _blank_zeros(values: dict) -> dict:
    """Dose boxes that are all 0 count as blank, on this screen and on its save: a change must
    never wipe the listed dose with them. Typed entry is as it was."""
    boxes = [values[field] for field in medicines.SLOTS]
    if any(boxes) and medicines.timing("-".join(box or "0" for box in boxes)) is None:
        for field in medicines.SLOTS:
            values[field] = ""
    if values["other"] and medicines.timing(values["other"]) is None:
        values["other"] = ""
    return values


def fingerprint(values) -> str:
    return said_hash(json.dumps(values, sort_keys=True))


# --- matching the list ------------------------------------------------------

def _flat(value) -> str:
    return "".join((value or "").split()).casefold()


def _read_pattern(values: dict) -> str | None:
    boxes = [values[slot] for slot in medicines.SLOTS]
    return "-".join(box or "0" for box in boxes) if any(boxes) else values["other"] or None


def differences(medicine, values: dict) -> set:
    """What was read that differs from the list: "strength", "dose", or "written" (the same
    dose or not: one of the two is not numbers, so the app cannot say). Blanks are not compared."""
    pattern, listed = medicines.timing(_read_pattern(values)), medicines.timing(medicine["pattern"])
    found = set()
    if values["strength"] and _flat(values["strength"]) != _flat(medicine["strength"]):
        found.add("strength")
    if pattern is not None and pattern != listed:
        found.add("written" if listed is not None and str in (type(pattern), type(listed)) else "dose")
    if values["units"]:
        units = parse_milli(values["units"])
        if units is None or units != medicine["units_milli"]:
            found.add("dose")
    return found


def unread(drafted: dict) -> tuple:
    """The parts of a line that the computer did not read, of those that say if it changed."""
    first = initial_row(drafted)
    return tuple(part for part, value in (("strength", first["strength"]), ("dose", _read_pattern(first)))
                 if not value)


def person_medicines(person_id: int) -> list:
    return g.store.query("SELECT * FROM medicines WHERE family_id=:fid AND person_id=:p AND status!='void' "
                         "ORDER BY id", {"p": person_id})


def matching(listed: list, name: str) -> tuple[list, list]:
    """(current, stopped) medicines of this name, by the core's name_key."""
    key = name_key(name) if name else ""
    found = [m for m in listed if key and name_key(m["name"]) == key]
    return ([m for m in found if m["status"] == "current"], [m for m in found if m["status"] == "stopped"])


# --- follow-up and tests (slips linked to a visit) --------------------------

def follow_up_kind(visit, when: str | None) -> str:
    """"visit": a tick creates the next visit. "follow": a follow-up with a date to enter."""
    if not when or when <= visit["visit_date"] or when < clock.today().isoformat():
        return "follow"
    planned = g.store.one("SELECT 1 FROM visits WHERE family_id=:fid AND person_id=:p AND doctor_id=:d "
                          "AND visit_date=:when", {"p": visit["person_id"], "d": visit["doctor_id"], "when": when})
    return "follow" if planned else "visit"


def extra_lines(draft: dict) -> list:
    """The draft's lines that are not medicines: (prefix, name shown, task)."""
    lines = []
    follow_up = draft["follow_up"]
    if follow_up["text"] or follow_up["date"]:
        lines.append(("fu-", t("slip.follow_up_line"), follow_up["text"] or t("slip.follow_up_task")))
    lines += [(f"test-{n}-", test, test) for n, test in enumerate(draft["tests"])]
    return lines


# --- saving (inside the caller's transaction) -------------------------------

class Problems(Exception):
    """Nothing is saved. `asked` are the typed-but-unticked lines now being asked about."""

    def __init__(self, errors: dict, status: int = 400, asked: dict | None = None):
        super().__init__("not saved")
        self.errors, self.status, self.asked = errors, status, asked or {}


def _asks(data, prefix: str, values, line: str, errors: dict, asked: dict) -> None:
    """A line that was typed into but not ticked is asked about once, never dropped."""
    mark = fingerprint(values)
    asked[prefix] = mark
    if data.get(prefix + "asked") != mark:
        errors[prefix + "tick"] = t("slip.error.edited", line=line)


def _picked_doctor(data, form: Form) -> str | None:
    """Who wrote an unlinked slip: a prescriber's name, or None when not known."""
    if not clean(data.get("doctor")):
        if clean(data.get("doctor_name")):  # never drop a typed name
            form.fail("doctor_name", "slip.error.who_other")
        return None
    doctor, typed = read_doctor(form)
    return doctor["name"] if doctor else typed


def _changed_dose(form_errors: dict, medicine, values: dict, prefix: str) -> dict:
    """Blank strength keeps the list's. Blank pattern keeps the list's, with its units unless
    units were typed; a new pattern never inherits the old units. Then the core reads it."""
    filled = {field: values[field] for field in DOSE}
    filled["strength"] = values["strength"] or medicine["strength"] or ""
    if not _read_pattern(values):
        kept = medicines.slots(medicine["pattern"])
        filled.update(kept)
        if not values["units"] and not medicines.NUMERIC_PATTERN.fullmatch(medicine["pattern"] or ""):
            filled["units"] = milli(medicine["units_milli"])
    form = Form({prefix + name: value for name, value in filled.items()})
    result = medicines.read_dose(form, prefix)
    form_errors.update(form.errors)
    return result


def _dose_words(medicine) -> str:
    return ", ".join(filter(None, [medicine["strength"], dose(medicine) or t("dose.not_recorded")]))


def save(report, draft: dict, data) -> int:
    """Write every ticked line, or raise and write nothing. Returns the medicines saved."""
    store, person_id, by = g.store, report["person_id"], g.user["display_name"]
    # Read here, not before the transaction: a doctor merge may have moved the visit.
    visit = store.get("visits", report["visit_id"]) if report["visit_id"] else None
    listed = person_medicines(person_id)
    form = Form(data)
    errors, asked, status = {}, {}, 400
    changes, additions, used, ticked = [], [], {}, 0
    rows = [posted_row(data, i) for i in range(len(draft["medicines"]))]
    prescriber = None
    if visit:
        prescriber = store.get("doctors", visit["doctor_id"])["name"]
    elif any(data.get(f"slip-{i}-tick") for i in range(len(rows))):
        prescriber = _picked_doctor(data, form)

    for i, values in enumerate(rows):
        prefix, n = f"slip-{i}-", i + 1
        if not data.get(prefix + "tick"):
            if values != initial_row(draft["medicines"][i]):
                _asks(data, prefix, values, t("medicine.number", n=n), errors, asked)
            continue
        ticked += 1
        name = values["name"]
        if not name:
            errors[prefix + "name"] = t("slip.error.name", n=n)
            continue
        current, _ = matching(listed, name)
        choice = values["choice"]
        chosen = None
        if row_id(choice):
            chosen = store.find("medicines", choice)
            if chosen is None or chosen["person_id"] != person_id:
                abort(404)
            seen = row_id(data.get(f"{prefix}seen-{chosen['id']}"))
            if chosen["status"] != "current" or medicines.latest_event_id(store, chosen["id"]) != seen:
                errors[prefix + "tick"] = t("slip.error.stale", who=medicines.last_editor(store, chosen["id"]),
                                            name=chosen["name"], now=_dose_words(chosen))
                status = 409
                continue
        if any(not differences(medicine, values) for medicine in current):
            errors[prefix + "tick"] = t("slip.error.same", n=n)
            status = 409
            continue
        if (choice and choice != "new" and (chosen is None or chosen["id"] not in [m["id"] for m in current])) \
                or (current and not choice):
            errors[prefix + "choice"] = t("slip.error.choose", n=n)
            status = 409
            continue
        duration = form.text(prefix + "duration")
        reason = t("slip.reason", duration=duration) if duration else None

        if chosen is None:
            new = medicines.read_medicine(form, prefix)
            new["prescriber"] = prescriber
            if visit:
                new["start_date"] = visit["visit_date"]
            additions.append((prefix, new, reason, choice == "new"))
            continue

        if chosen["id"] in used:
            errors[prefix + "choice"] = t("slip.error.twice", first=used[chosen["id"]], second=n,
                                          name=chosen["name"])
            continue
        used[chosen["id"]] = n
        why, when = "changed", None
        if visit:
            when = form.day(prefix + "date", latest=clock.today()) or visit["visit_date"]
        else:
            why = values["why"]
            if why == "changed":
                when = form.day(prefix + "date")
                if not values["date"]:
                    errors[prefix + "date"] = t("slip.error.date", n=n)
            elif why != "correct":
                errors[prefix + "why"] = t("slip.error.choose", n=n)
            if values["start_date"]:
                errors[prefix + "start_date"] = t("slip.error.start_new")
        new_dose = _changed_dose(errors, chosen, values, prefix)
        changes.append((prefix, chosen, row_id(data.get(f"{prefix}seen-{chosen['id']}")), new_dose, why, when,
                        reason))

    extras = []
    if visit:
        follow_up = draft["follow_up"]
        for prefix, line, task in extra_lines(draft):
            kind = follow_up_kind(visit, follow_up["date"]) if prefix == "fu-" else "follow"
            by_when = clean(data.get(prefix + "by"))
            if not data.get(prefix + "tick"):
                if by_when:
                    _asks(data, prefix, by_when, line, errors, asked)
                continue
            ticked += 1
            if prefix == "fu-" and data.get("fu-as") != kind:  # the offer changed since the page was shown
                errors[prefix + "tick"] = t("slip.error.follow_changed")
                status = 409
            elif kind == "visit":
                extras.append((kind, task, follow_up["date"]))
            else:
                due = form.day(prefix + "by", required=True)
                if not by_when:
                    errors[prefix + "by"] = t("slip.error.by_when", line=line)
                extras.append((kind, task, due))

    errors = {**form.errors, **errors}
    if errors:
        raise Problems(errors, status, asked)
    if not ticked:
        raise Problems({"form": t("slip.error.nothing")})
    _write(visit, person_id, by, prescriber, changes, additions, extras)
    return len(changes) + len(additions)


def _write(visit, person_id, by, prescriber, changes, additions, extras) -> None:
    store = g.store
    visit_id = visit["id"] if visit else None
    for prefix, medicine, seen, values, why, when, reason in changes:
        try:
            if why == "correct":
                kept = {key: medicine[key] for key in ("name", "purpose", "prescriber", "start_date")}
                medicines.correct(store, medicine["id"], {**kept, **values}, seen=seen, by=by, reason=reason,
                                  source="photo")
            else:
                medicines.change(store, medicine["id"], values, when, seen=seen, by=by, reason=reason,
                                 changed_by=None if visit else prescriber, visit_id=visit_id,
                                 field=prefix + "date", same_field=prefix + "choice", source="photo")
        except medicines.DateClash as clash:  # show this row's date field
            raise Problems({prefix + "date": clash.errors["form"]}) from None
        except FormError as error:
            raise Problems(error.errors) from None
    try:
        medicines.check_duplicates(store, person_id, [(prefix, new["name"], anyway)
                                                      for prefix, new, _, anyway in additions])
    except FormError as error:
        raise Problems({name.replace("-dup", "-choice"): t("slip.error.choose", n=int(name.split("-")[1]) + 1)
                        for name in error.errors}, 409) from None
    for prefix, new, reason, _ in additions:
        try:
            medicines.add(store, person_id, {**new, "stock_milli": None, "stock_date": None}, by=by,
                          visit_id=visit_id, reason=reason, source="photo")
        except medicines.DateClash as clash:
            raise Problems({prefix + "tick": clash.errors["form"]}) from None
    for kind, task, when in extras:
        if kind == "visit":
            add_visit(store, person_id, {
                "doctor_id": visit["doctor_id"], "doctor_name": None, "specialty": visit["specialty"],
                "place": visit["place"], "visit_date": when, "visit_time": None, "reason": None,
                "tell_doctor": None})
        else:
            store.insert("follow_ups", person_id=person_id, visit_id=visit_id, task=task[:LONG],
                         owner_name=by, due_date=when, created_at=clock.now())
    if visit:  # like every other part of the wrap-up, in case the visit was reopened
        _complete(store, visit_id)


# --- showing ----------------------------------------------------------------

def view_rows(report, draft: dict, data=None, asked=None) -> list:
    """Each medicine line as the screen needs it. `data` is what was posted, if anything."""
    listed = person_medicines(report["person_id"])
    all_values = [posted_row(data, i) if data is not None else initial_row(drafted)
                  for i, drafted in enumerate(draft["medicines"])]
    names = [name_key(v["name"]) if v["name"] else "" for v in all_values]
    events = person_history(g.store, report["person_id"])[1]
    rows = []
    for i, (drafted, values) in enumerate(zip(draft["medicines"], all_values)):
        prefix = f"slip-{i}-"
        current, stopped = matching(listed, values["name"])
        ticked = bool(data is not None and data.get(prefix + "tick"))
        same = next((m for m in current if not differences(m, values)), None)
        found = set().union(*(differences(m, values) for m in current))
        missing = unread(drafted)
        if same:  # nothing differs, but a part not read is never proof that nothing changed
            case = "unread" if missing or not values["strength"] or not _read_pattern(values) else "same"
        else:
            case = "differs" if current else "stopped" if stopped else "new"
        check = {field: t("slip.check") for field in ("name", "strength", "duration") if drafted[field] is None}
        if "dose" in missing:
            check["dose"] = t("slip.check_dose")
        stopped_on = None
        if case == "stopped":
            stopped_on = max((e["event_date"] for e in events
                              if e["medicine_id"] == stopped[-1]["id"] and e["kind"] == "stopped"), default=None)
        candidates = list(current)
        chosen = g.store.find("medicines", values["choice"]) if row_id(values["choice"]) else None
        # Chosen, then the name was edited away from it: keep the choice in sight to be undone.
        if chosen and chosen["person_id"] == report["person_id"] and chosen["status"] == "current" \
                and chosen["id"] not in [m["id"] for m in current]:
            candidates.append(chosen)
        missing = missing or tuple(part for part, value in (("strength", values["strength"]),
                                                            ("dose", _read_pattern(values))) if not value)
        rows.append({
            "i": i, "n": i + 1, "prefix": prefix, "case": case, "ticked": ticked, "check": check,
            "values": {prefix + field: value for field, value in values.items()},
            "asked": (asked or {}).get(prefix), "same": same, "stopped_on": stopped_on,
            "twin": bool(names[i]) and names.count(names[i]) > 1,
            "differs": next((kind for kind in ("dose", "strength", "written") if kind in found), None),
            "unread": "_".join(missing),
            "read": {"pattern": _read_pattern(values), "units_milli": parse_milli(values["units"])},
            "candidates": [{**dict(m), "seen": medicines.latest_event_id(g.store, m["id"]),
                            "words": _dose_words(m)} for m in candidates],
        })
    return rows
