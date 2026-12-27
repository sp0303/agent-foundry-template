"""Medicines and their history. Only this module writes `medicines` or
`medicine_events`, always both in one transaction (architecture.md 5.1, 5.3).

The functions that write expect a transaction to be open already."""
import json
import re
from datetime import date, timedelta

from flask import Blueprint, abort, g, request

from . import clock, versions
from .brief import (_order, _warning, build_brief, completed_visits, describe, kept,
                    person_history, timeline, title_of, unanswered)
from .forms import LONG, Form, FormError, Stale, clean, form_key, new_form_key, parse_milli, row_id
from .doctors import name_key
from .fmt import day, dose_display, fraction, milli
from .text import t
from .web import go, page, person_of, saved

bp = Blueprint("medicines", __name__)

MAX_UNITS = 100_000
NUMERIC_PATTERN = re.compile(r"[0-9]+(\.[0-9]+)?(-[0-9]+(\.[0-9]+)?){2,3}")
SLOTS = ("morning", "afternoon", "night")


# --- pure functions ---------------------------------------------------------

def pattern_units(pattern: str | None) -> int | None:
    """Units a day in thousandths for '1-0-1' style patterns; None for free text."""
    if not pattern or not NUMERIC_PATTERN.fullmatch(pattern):
        return None
    parts = [parse_milli(part) for part in pattern.split("-")]
    if None in parts:
        raise ValueError("too many decimals")
    return sum(parts)


def run_out(medicine) -> date | None:
    """The first day without a full day's doses, or None when it cannot be worked out."""
    if (medicine["status"] != "current" or medicine["stock_milli"] is None
            or not medicine["units_milli"]):
        return None
    days = medicine["stock_milli"] // medicine["units_milli"]
    if days > 3650:
        return None
    return date.fromisoformat(medicine["stock_date"]) + timedelta(days=days)


def rebased_stock(stock: int, stock_date: str, old_units: int, change_date: str) -> tuple[int, str]:
    """What should be left on the day the units per day change."""
    days = (date.fromisoformat(change_date) - date.fromisoformat(stock_date)).days
    return max(0, stock - old_units * days), change_date


def history_clash(start: str | None, events: list, today: str) -> tuple | None:
    """A medicine's dates must run: start, then each change or stop in the order recorded, none
    after today. Returns the first two dates that break this, or None. An undone stop does
    not count."""
    live = []
    for event in events:
        if event["event_date"] and event["event_date"] > today:
            return today, event["event_date"]
        if event["kind"] in ("changed", "stopped"):
            live.append(event)
        elif event["kind"] == "stop_undone":
            stops = [i for i, earlier in enumerate(live) if earlier["kind"] == "stopped"]
            if stops:
                del live[stops[-1]]
    previous = None
    for when in (start, *(event["event_date"] for event in live)):
        if not when:
            continue
        if when > today:
            return today, when
        if previous and when < previous:
            return previous, when
        previous = when
    return None


def pattern_from_steps(values: list) -> str | None:
    """Morning, afternoon, night amounts in thousandths -> '1-0-1'."""
    if not any(values):
        return None
    return "-".join(milli(value or 0) for value in values)


def slots(pattern: str | None) -> dict:
    """Split a three-part pattern back into the steppers; anything else is 'other'."""
    if pattern and NUMERIC_PATTERN.fullmatch(pattern) and pattern.count("-") == 2:
        return {**dict(zip(SLOTS, pattern.split("-"))), "other": ""}
    return {**dict.fromkeys(SLOTS, ""), "other": pattern or ""}


def dose_cells(pattern: str | None) -> list | None:
    """The three amounts of a morning-afternoon-night pattern, else None."""
    if pattern and NUMERIC_PATTERN.fullmatch(pattern) and pattern.count("-") == 2:
        return pattern.split("-")
    return None


PATTERN_FIELDS = (*SLOTS, "other", "units")  # one dose: never mixed from two people


def tidy_units(values: dict) -> dict:
    """Blank "units a day" when it only repeats the boxes (JavaScript fills it in)."""
    steps = [parse_milli(values.get(slot) or "0") for slot in SLOTS]
    if None not in steps and any(steps) and parse_milli(values.get("units") or "") == sum(steps):
        values = {**values, "units": ""}
    return values


# --- reading the forms ------------------------------------------------------

def read_dose(form: Form, prefix: str = "") -> dict:
    """Strength, pattern and units a day from a form or a repeated row."""
    strength = form.text(prefix + "strength")
    steps = [form.milli(prefix + slot, "0", "100") for slot in SLOTS]
    other = form.text(prefix + "other")
    pattern = pattern_from_steps(steps)
    if pattern and other:
        form.fail(prefix + "other", "medicine.error.both_patterns")
    pattern = pattern or other
    units = form.milli(prefix + "units", "0.01", "100")
    total = None
    try:
        total = pattern_units(pattern)
    except ValueError:
        form.fail(prefix + "other", "medicine.error.pattern")
    if total is not None:
        if not 10 <= total <= MAX_UNITS:
            form.fail(prefix + "other", "medicine.error.pattern")
        elif units is None and not clean(form.data.get(prefix + "units")):
            units = total
        elif units is not None and units != total:
            form.fail(prefix + "units", "medicine.error.units_mismatch", units=milli(total))
    return {"strength": strength, "pattern": pattern, "units_milli": units}


def read_medicine(form: Form, prefix: str = "") -> dict:
    """All the details of a new or corrected medicine."""
    return {
        "name": form.name(prefix + "name"),
        **read_dose(form, prefix),
        "purpose": form.text(prefix + "purpose", LONG),
        "prescriber": form.text(prefix + "prescriber"),
        "start_date": form.day(prefix + "start_date", latest=clock.today()),
    }


def read_stock(form: Form) -> dict:
    stock = form.milli("stock", "0", "10000")
    counted = form.day("stock_date", latest=clock.today())
    if stock is None:
        return {"stock_milli": None, "stock_date": None}
    return {"stock_milli": stock, "stock_date": counted or clock.today().isoformat()}


def form_values(medicine) -> dict:
    """The present values, to fill a form."""
    values = {key: medicine[key] or "" for key in ("name", "strength", "purpose", "prescriber", "start_date")}
    values.update(slots(medicine["pattern"]))
    numeric = bool(medicine["pattern"] and NUMERIC_PATTERN.fullmatch(medicine["pattern"]))
    values["units"] = "" if numeric else milli(medicine["units_milli"])
    return values


# --- writing (inside a transaction) ----------------------------------------

def latest_event_id(store, medicine_id: int) -> int:
    return store.one("SELECT COALESCE(MAX(id), 0) AS id FROM medicine_events "
                     "WHERE family_id=:fid AND medicine_id=:m", {"m": medicine_id})["id"]


def _record(store, medicine_id: int, kind: str, when: str | None, *, by: str,
            reason: str | None = None, visit_id: int | None = None, source: str = "typed") -> None:
    medicine = store.get("medicines", medicine_id)
    store.insert("medicine_events", medicine_id=medicine_id, kind=kind, event_date=when, reason=reason,
                 name=medicine["name"], strength=medicine["strength"], pattern=medicine["pattern"],
                 units_milli=medicine["units_milli"], purpose=medicine["purpose"],
                 prescriber=medicine["prescriber"], start_date=medicine["start_date"],
                 visit_id=visit_id, recorded_by=by, created_at=clock.now(), source=source)
    check_history(store, medicine_id)


class DateClash(FormError):
    """A write or a moved visit would leave a medicine's dates out of order."""


def check_history(store, medicine_id: int, moved_to: str | None = None) -> None:
    """The one check behind every write of medicine events. Inside a transaction, after the
    write, so that raising undoes it."""
    medicine = store.get("medicines", medicine_id)
    if medicine["status"] == "void":
        return
    events = store.query("SELECT * FROM medicine_events WHERE family_id=:fid AND medicine_id=:m ORDER BY id",
                         {"m": medicine_id})
    clash = history_clash(medicine["start_date"], events, clock.today().isoformat())
    if clash:
        other = clash[1] if clash[0] == moved_to else clash[0]
        raise DateClash({"form": t("medicine.error.clash", medicine=medicine["name"], date=day(other))})


def add(store, person_id: int, values: dict, *, by: str, visit_id: int | None = None,
        reason: str | None = None, source: str = "typed") -> int:
    medicine_id = store.insert("medicines", person_id=person_id, created_at=clock.now(), **values)
    _record(store, medicine_id, "started", values["start_date"], by=by, visit_id=visit_id, reason=reason,
            source=source)
    return medicine_id


def _history(store, medicine) -> list:
    medicines, events = person_history(store, medicine["person_id"])
    return [e for e in timeline([dict(medicine)], events) if e["medicine_id"] == medicine["id"]]


def _guard(store, medicine_id: int, seen: int, statuses=("current",)):
    """Refuse a form made before someone else's change."""
    medicine = store.get("medicines", medicine_id)
    if medicine["status"] not in statuses or latest_event_id(store, medicine_id) != seen:
        raise Stale(medicine_id)
    return medicine


def _check_date(store, medicine, when: str, field: str) -> None:
    dates = [e["date"] for e in _history(store, medicine) if e["kind"] != "started"]
    earliest = max(filter(None, [medicine["start_date"], *dates]), default=None)
    if when > clock.today().isoformat():
        raise FormError({field: t("error.date_future")})
    if earliest and when < earliest:
        raise FormError({field: t("medicine.error.date_order", date=day(earliest))})


def change(store, medicine_id: int, values: dict, when: str, *, seen: int, by: str,
           reason: str | None = None, changed_by: str | None = None, visit_id: int | None = None,
           field: str = "date", same_field: str = "strength", source: str = "typed") -> None:
    medicine = _guard(store, medicine_id, seen)
    if all(values[key] == medicine[key] for key in ("strength", "pattern", "units_milli")):
        raise FormError({same_field: t("medicine.error.no_change")})
    _check_date(store, medicine, when, field)
    update = {key: values[key] for key in ("strength", "pattern", "units_milli")}
    if changed_by:
        update["prescriber"] = changed_by
    stock, counted = medicine["stock_milli"], medicine["stock_date"]
    if values["strength"] != medicine["strength"]:
        stock, counted = None, None  # the old tablets no longer match
    elif values["units_milli"] != medicine["units_milli"] and stock is not None and counted <= when:
        # Old rate up to the change, new rate after it. As-needed use counts as nothing.
        stock, counted = rebased_stock(stock, counted, medicine["units_milli"] or 0, when)
    store.update("medicines", medicine_id, stock_milli=stock, stock_date=counted, **update)
    _record(store, medicine_id, "changed", when, by=by, reason=reason, visit_id=visit_id, source=source)


def stop(store, medicine_id: int, when: str, *, seen: int, by: str, reason: str | None = None,
         visit_id: int | None = None, field: str = "date") -> None:
    medicine = _guard(store, medicine_id, seen)
    _check_date(store, medicine, when, field)
    store.update("medicines", medicine_id, status="stopped")
    _record(store, medicine_id, "stopped", when, by=by, reason=reason, visit_id=visit_id)


def correct(store, medicine_id: int, values: dict, *, seen: int, by: str, reason: str | None = None,
            source: str = "typed") -> None:
    """Fix a typing mistake. It is not a treatment change and leaves the stock alone."""
    medicine = _guard(store, medicine_id, seen, ("current", "stopped"))
    start = values["start_date"]
    if start:
        later = [e["date"] for e in _history(store, medicine) if e["kind"] != "started" and e["date"]]
        if later and start > min(later):
                raise FormError({"start_date": t("medicine.error.start_order", date=day(min(later)))})
    store.update("medicines", medicine_id, **values)
    _record(store, medicine_id, "corrected", clock.today().isoformat(), by=by, reason=reason, source=source)


def undo_stop(store, medicine_id: int, *, by: str) -> None:
    if store.get("medicines", medicine_id)["status"] != "stopped":
        raise Stale()
    store.update("medicines", medicine_id, status="current")
    _record(store, medicine_id, "stop_undone", clock.today().isoformat(), by=by)


def void(store, medicine_id: int, *, by: str) -> None:
    if store.get("medicines", medicine_id)["status"] == "void":
        return
    store.update("medicines", medicine_id, status="void")
    _record(store, medicine_id, "voided", clock.today().isoformat(), by=by)


# --- pages -----------------------------------------------------------------

def current_names(store, person_id: int) -> set:
    return {name_key(m["name"]) for m in store.query(
        "SELECT name FROM medicines WHERE family_id=:fid AND person_id=:p AND status='current'", {"p": person_id})}


def check_duplicates(store, person_id: int, rows: list) -> None:
    """Inside a transaction. `rows` are (form prefix, name, added anyway). Raises FormError."""
    names, errors = current_names(store, person_id), {}
    for prefix, name, anyway in rows:
        if name_key(name) in names and not anyway:
            errors[prefix + "dup"] = t("medicine.error.duplicate")
        names.add(name_key(name))
    if errors:
        raise FormError(errors)


def move_visit(store, visit_id: int, old: str, new: str) -> None:
    """Inside a transaction: a corrected visit date takes what was recorded on it."""
    params = {"v": visit_id, "old": old, "new": new}
    store.execute("UPDATE medicines SET start_date=:new WHERE family_id=:fid AND start_date=:old AND id IN "
                  "(SELECT medicine_id FROM medicine_events WHERE family_id=:fid AND visit_id=:v "
                  " AND kind='started')", params)
    store.execute("UPDATE medicine_events SET start_date=:new WHERE family_id=:fid AND visit_id=:v "
                  "AND kind='started'", params)  # it always holds the visit's date
    store.execute("UPDATE medicine_events SET event_date=:new WHERE family_id=:fid AND visit_id=:v "
                  "AND event_date=:old", params)
    for row in store.query("SELECT DISTINCT medicine_id FROM medicine_events "
                           "WHERE family_id=:fid AND visit_id=:v", {"v": visit_id}):
        check_history(store, row["medicine_id"], moved_to=new)


def known_prescribers() -> list[str]:
    return [row["name"] for row in g.store.query(
        "SELECT name FROM doctors WHERE family_id=:fid ORDER BY name")]


def with_run_out(medicine, today: date | None = None) -> dict:
    today = today or clock.today()
    end = run_out(medicine)
    row = dict(medicine)
    if end:
        row["run_out"] = end.isoformat()
        row["last_covered"] = (end - timedelta(days=1)).isoformat()
        row["buy_soon"] = end <= today + timedelta(days=7)
    return row


def _stopped_dates(events: list) -> dict[int, str]:
    live: dict[int, list[str]] = {}
    for event in events:
        mid = event["medicine_id"]
        if event["kind"] == "stopped" and event["event_date"]:
            live.setdefault(mid, []).append(event["event_date"])
        elif event["kind"] == "stop_undone" and live.get(mid):
            live[mid].pop()
    return {mid: dates[-1] for mid, dates in live.items() if dates}


def _history_what(entry: dict) -> str:
    kind, name, frm, to = entry["kind"], entry["name"], entry["frm"] or {}, entry["to"] or {}
    if kind == "started":
        label = title_of(name, to.get("strength"))
        if to.get("pattern") or to.get("units_milli"):
            return f"{label}, {dose_display(to)}"
        return label
    if kind == "stopped":
        return title_of(name, frm.get("strength"))
    unknown = t("dose.unknown")
    strength_changed = frm.get("strength") != to.get("strength")
    old_has_dose = bool(frm.get("pattern") or frm.get("units_milli"))
    new_has_dose = bool(to.get("pattern") or to.get("units_milli"))
    old_dose = dose_display(frm)
    new_dose = dose_display(to)
    dose_changed = (old_has_dose != new_has_dose) or (old_dose != new_dose)
    old_strength, new_strength = frm.get("strength") or unknown, to.get("strength") or unknown
    if strength_changed and dose_changed:
        return t("change.both", name=name, old=f"{old_strength}, {old_dose}",
                 new=f"{new_strength}, {new_dose}")
    if strength_changed:
        return t("change.both", name=name, old=old_strength, new=new_strength)
    label = title_of(name, to.get("strength"))
    if not dose_changed:
        old_units, new_units = frm.get("units_milli"), to.get("units_milli")
        if frm.get("pattern") != to.get("pattern"):
            old_dose = frm.get("pattern") or unknown
            new_dose = to.get("pattern") or unknown
        else:
            old_dose = t("dose.per_day", units=fraction(milli(old_units))) if old_units else unknown
            new_dose = t("dose.per_day", units=fraction(milli(new_units))) if new_units else unknown
    return t("change.dose", name=label, old=old_dose, new=new_dose)


def _change_subline(when: str, note: str | None) -> str:
    return f"{when}. {note}" if note else f"{when}."


def _since_changes(store, person_id: int, medicines: list, events: list) -> dict:
    """The same changes the next brief would list (or since the last completed visit if none
    is planned), splitting strength changes into was/now cards."""
    empty = {"since_visit": None, "since_basis": "none", "since_warning": None,
             "med_tags": {}, "strength_changes": [], "other_changes": []}
    planned = store.query(
        "SELECT v.* FROM visits v "
        "WHERE v.family_id=:fid AND v.person_id=:p AND v.status='planned' AND v.visit_date>=:today "
        "ORDER BY v.visit_date, COALESCE(v.visit_time, '00:00'), v.id LIMIT 1",
        {"p": person_id, "today": clock.today().isoformat()})
    completed = completed_visits(store, person_id)
    med_tags: dict = {}
    if planned:
        next_brief = build_brief(store, planned[0])
        since = next_brief["since"]
        basis = next_brief["basis"]
        warning = next_brief["warning"]
        med_tags = {m["id"]: m["tag"] for m in next_brief["medicines"] if m["tag"]}
    elif completed:
        since = dict(max(completed, key=_order))
        basis = "same_doctor"
        warning = _warning(unanswered(completed, since))
    else:
        return empty
    if since is None:
        return {**empty, "since_basis": basis, "since_warning": warning}
    entries = kept(timeline(medicines, events), since, basis)
    prescribers = {e["id"]: e["prescriber"] for e in events}
    if not planned:
        for entry in entries:
            if entry["kind"] == "started":
                med_tags[entry["medicine_id"]] = "started"
            elif entry["kind"] == "changed":
                med_tags.setdefault(entry["medicine_id"], "changed")
    strength_changes, other_changes = [], []
    for entry in entries:
        described = describe(entry)
        frm, to = entry["frm"] or {}, entry["to"] or {}
        if entry["kind"] == "changed" and frm.get("strength") != to.get("strength"):
            old_has_dose = bool(frm.get("pattern") or frm.get("units_milli"))
            new_has_dose = bool(to.get("pattern") or to.get("units_milli"))
            old_dose = dose_display(frm)
            new_dose = dose_display(to)
            dose_changed = (old_has_dose != new_has_dose) or (old_dose != new_dose)
            strength_changes.append({
                "name": entry["name"],
                "verb": described["verb"],
                "was": frm.get("strength") or t("dose.unknown"),
                "now": to.get("strength") or t("dose.unknown"),
                "dose_changed": dose_changed,
                "old_dose": old_dose if dose_changed else None,
                "new_dose": new_dose if dose_changed else None,
                "date": described["date"],
                "reason": entry["reason"],
                "prescriber": prescribers.get(entry["seq"]),
            })
        else:
            other_changes.append({
                "verb": described["verb"],
                "what": _history_what(entry),
                "line": _change_subline(described["date"], described["note"]),
            })
    return {
        "since_visit": since,
        "since_basis": basis,
        "since_warning": warning,
        "med_tags": med_tags,
        "strength_changes": strength_changes,
        "other_changes": other_changes,
    }


@bp.get("/people/<int:person_id>/medicines")
def index(person_id):
    person = g.store.get("persons", person_id)
    raw_medicines, events = person_history(g.store, person_id)
    changes = _since_changes(g.store, person_id, raw_medicines, events)
    stopped_dates = _stopped_dates(events)
    rows = []
    for m in sorted(raw_medicines, key=lambda r: (r["name"].casefold(), r["id"])):
        item = with_run_out(m)
        item["tag"] = changes["med_tags"].get(m["id"])
        if m["status"] == "stopped":
            item["stopped_date"] = stopped_dates.get(m["id"])
        rows.append(item)
    current = [m for m in rows if m["status"] == "current"]
    buy_soon = sorted((m for m in current if m.get("buy_soon")), key=lambda m: m["run_out"])
    taking = buy_soon + [m for m in current if not m.get("buy_soon")]
    return page("medicines.html", person=person,
                buy_soon=buy_soon,
                current=[m for m in current if not m.get("buy_soon")],
                taking=taking,
                stopped=[m for m in rows if m["status"] == "stopped"],
                void=[m for m in rows if m["status"] == "void"],
                **changes)


@bp.route("/people/<int:person_id>/medicines/new", methods=["GET", "POST"])
def new(person_id):
    person = g.store.get("persons", person_id)
    values, errors, status = {}, {}, 400
    if request.method == "GET":
        source_id = request.args.get("from")
        if source_id is not None:  # start a stopped one again
            source = g.store.get("medicines", source_id)
            if source["person_id"] != person_id:
                abort(404)
            values = {**form_values(source), "start_date": clock.today().isoformat()}
    else:
        values = request.form
        form = Form(request.form)
        medicine = {**read_medicine(form), **read_stock(form)}
        if not form.errors:
            try:
                with g.store.tx():
                    if g.store.use_form(form_key(request.form)):
                        check_duplicates(g.store, person_id, [("", medicine["name"], request.form.get("dup"))])
                        add(g.store, person_id, medicine, by=g.user["display_name"])
            except FormError as error:
                errors, status = error.errors, 409
            else:
                if "again" in request.form:
                    return saved("flash.medicine_saved", "medicines.new", person_id=person_id)
                return saved("flash.medicine_saved", "medicines.index", person_id=person_id)
        else:
            errors = form.errors
    return page("medicine_form.html", status if errors else 200, person=person, values=values,
                errors=errors, prescribers=known_prescribers(), form_key=new_form_key(),
                today=clock.today().isoformat())


def _history_rows(medicine) -> list:
    """What happened to one medicine, newest first, for its page."""
    events = g.store.query("SELECT * FROM medicine_events WHERE family_id=:fid AND medicine_id=:m ORDER BY id",
                           {"m": medicine["id"]})
    rows, current = [], None
    for event in events:
        values = {key: event[key] for key in ("strength", "pattern", "units_milli")}
        kind = event["kind"]
        entry = {"kind": kind, "name": event["name"], "purpose": event["purpose"], "reason": event["reason"],
                 "date": event["event_date"], "frm": current, "to": values}
        if kind in ("started", "changed", "stopped"):
            words = {**describe(entry), "what": _history_what(entry)}
        else:
            words = {"verb": t(f"change.{kind}"), "what": "",
                     "date": describe({**entry, "kind": "stopped"})["date"], "note": None}
        rows.append({**words, "by": event["recorded_by"], "kind": kind, "photo": event["source"] == "photo"})
        current = values
    return rows[::-1]


STOCK_LABELS = {"stock": "medicine.stock", "stock_date": "medicine.stock_date"}
def stock_shape(medicine) -> dict:
    return {"stock": milli(medicine["stock_milli"]), "stock_date": medicine["stock_date"] or ""}


def _show(medicine, status: int = 200, errors=None, values=None, conflict=None, ask_undo=False):
    return page("medicine.html", status, person=person_of(medicine), medicine=with_run_out(medicine),
                history=_history_rows(medicine), errors=errors or {}, values=values or {},
                base=conflict["base"] if conflict else versions.snapshot(stock_shape(medicine)),
                conflict=conflict, ask_undo=ask_undo, today=clock.today().isoformat())


@bp.get("/medicines/<int:medicine_id>")
def show(medicine_id):
    return _show(g.store.get("medicines", medicine_id))


def last_editor(store, medicine_id: int) -> str:
    row = store.one("SELECT recorded_by FROM medicine_events WHERE family_id=:fid AND medicine_id=:m "
                      "ORDER BY id DESC LIMIT 1", {"m": medicine_id})
    return row["recorded_by"] if row else t("conflict.someone")


def _action(medicine_id: int, action: str, statuses: tuple):
    """The change, stop and correct pages share their stale-form handling."""
    medicine = g.store.get("medicines", medicine_id)
    errors, stale, values, stale_by = {}, False, None, None
    if request.method == "POST":
        values = request.form
        form = Form(request.form)
        seen = row_id(request.form.get("seen"))
        by = g.user["display_name"]
        if action == "change":
            data = read_dose(form)
            when = form.day("date", required=True)
            reason, changed_by = form.text("reason", LONG), form.text("changed_by")
        elif action == "stop":
            when = form.day("date", required=True)
            reason = form.text("reason", LONG)
        else:
            data = read_medicine(form)
        if not form.errors:
            try:
                with g.store.tx():
                    if action == "change":
                        change(g.store, medicine_id, data, when, seen=seen, by=by, reason=reason,
                               changed_by=changed_by)
                    elif action == "stop":
                        stop(g.store, medicine_id, when, seen=seen, by=by, reason=reason)
                    else:
                        correct(g.store, medicine_id, data, seen=seen, by=by)
                return saved(f"flash.medicine_{action}", "medicines.show", medicine_id=medicine_id)
            except Stale:
                stale = True
            except FormError as error:
                errors = error.errors
        else:
            errors = form.errors
    medicine = g.store.get("medicines", medicine_id)
    if request.method == "GET" and medicine["status"] not in statuses:
        stale = True
    current = form_values(medicine)
    base = versions.snapshot(current)
    if values is None:
        values = {**current, "date": clock.today().isoformat()}
    elif stale:  # typed values stay; what was left alone now shows the present values
        values = versions.merge(versions.read_base(values) or {}, json.loads(base), tidy_units(values.to_dict()),
                                together=[PATTERN_FIELDS])
        stale_by = last_editor(g.store, medicine_id)
    else:
        base = request.form.get("base", base)
    status = 409 if stale else 400 if errors else 200
    return page("medicine_action.html", status, action=action, person=person_of(medicine), medicine=medicine,
                values=values, errors=errors, stale=stale, stale_by=stale_by, base=base, posted=request.form, open_form=medicine["status"] in statuses,
                seen=latest_event_id(g.store, medicine_id), prescribers=known_prescribers(),
                today=clock.today().isoformat())


@bp.route("/medicines/<int:medicine_id>/change", methods=["GET", "POST"])
def change_page(medicine_id):
    return _action(medicine_id, "change", ("current",))


@bp.route("/medicines/<int:medicine_id>/stop", methods=["GET", "POST"])
def stop_page(medicine_id):
    return _action(medicine_id, "stop", ("current",))


@bp.route("/medicines/<int:medicine_id>/correct", methods=["GET", "POST"])
def correct_page(medicine_id):
    return _action(medicine_id, "correct", ("current", "stopped"))


@bp.post("/medicines/<int:medicine_id>/undo-stop")
def undo_stop_post(medicine_id):
    medicine = g.store.get("medicines", medicine_id)
    if (medicine["status"] == "stopped" and not request.form.get("dup")
            and name_key(medicine["name"]) in current_names(g.store, medicine["person_id"])):
        return _show(medicine, 409, errors={"form": t("medicine.error.duplicate")}, ask_undo=True)
    try:
        with g.store.tx():
            undo_stop(g.store, medicine_id, by=g.user["display_name"])
    except Stale:
        return _show(medicine, 409, errors={"form": t("medicine.error.not_stopped")})
    return saved("flash.medicine_undo_stop", "medicines.show", medicine_id=medicine_id)


@bp.post("/medicines/<int:medicine_id>/void")
def void_post(medicine_id):
    medicine = g.store.get("medicines", medicine_id)
    with g.store.tx():
        void(g.store, medicine_id, by=g.user["display_name"])
    return saved("flash.medicine_void", "medicines.index", person_id=medicine["person_id"])


@bp.post("/medicines/<int:medicine_id>/stock")
def stock_post(medicine_id):
    medicine = g.store.get("medicines", medicine_id)
    form = Form(request.form)
    values = read_stock(form)
    if values["stock_milli"] is None and "stock" not in form.errors:
        form.fail("stock", "error.required")
    if form.errors:
        return _show(medicine, 400, errors=form.errors, values=request.form)
    with g.store.tx():
        medicine = g.store.get("medicines", medicine_id)
        conflict, changed = None, 0
        if medicine["status"] == "current":
            mine = {"stock": milli(values["stock_milli"]), "stock_date": values["stock_date"]}
            conflict = versions.check(g.store, "medicines", medicine_id, stock_shape(medicine), mine,
                                      request.form, STOCK_LABELS)
            if conflict is None:
                versions.touch(g.store, "medicines", medicine_id)
                changed = g.store.execute(
                    "UPDATE medicines SET stock_milli=:s, stock_date=:d WHERE id=:id AND family_id=:fid "
                    "AND status='current'",
                    {"s": values["stock_milli"], "d": values["stock_date"], "id": medicine_id})
    if conflict:
        return _show(g.store.get("medicines", medicine_id), 409, values=conflict["values"], conflict=conflict)
    if not changed:
        return _show(g.store.get("medicines", medicine_id), 409,
                     errors={"form": t("medicine.error.not_current")})
    return saved("flash.stock_saved", "medicines.show", medicine_id=medicine_id)
