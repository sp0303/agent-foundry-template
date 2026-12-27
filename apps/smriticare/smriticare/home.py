"""Home: what needs attention, for all people (architecture.md 5.10)."""
from collections import Counter
from datetime import date, timedelta
import hashlib
import hmac

from flask import Blueprint, g, make_response, request

from . import auth, clock
from .brief import (_order, _warning, build_brief, completed_visits, describe, kept,
                    person_history, timeline, unanswered)
from .fmt import dose, dose_display, fraction
from .forms import row_id
from .medicines import dose_cells, with_run_out
from .text import DAYS, MONTHS
from .web import page

bp = Blueprint("home", __name__)

PERSON_COOKIE = "smriticare_person"
VISITS = ("SELECT v.*, d.name AS doctor, p.name AS person, "
          "(SELECT COUNT(*) FROM reports r WHERE r.family_id=v.family_id AND r.visit_id=v.id) AS photos "
          "FROM visits v JOIN doctors d ON d.id=v.doctor_id AND d.family_id=v.family_id "
          "JOIN persons p ON p.id=v.person_id AND p.family_id=v.family_id WHERE v.family_id=:fid ")
ORDER = " ORDER BY v.visit_date, COALESCE(v.visit_time, '00:00'), v.id"


def short_names(persons: list) -> dict[int, str]:
    """First word of each name, or the full name when two people in the family share it."""
    firsts = {}
    for person in persons:
        words = person["name"].split()
        firsts[person["id"]] = words[0] if words else person["name"]
    counts = Counter(word.casefold() for word in firsts.values())
    return {
        person["id"]: person["name"] if counts[firsts[person["id"]].casefold()] > 1 else firsts[person["id"]]
        for person in persons
    }


def home_dose_cells(pattern: str | None) -> list[str] | None:
    """Three raw morning-afternoon-night strings, else None (including when any box > 4 chars)."""
    cells = dose_cells(pattern)
    if cells and any(len(part) > 4 for part in cells):
        return None
    return cells


def split_medicines(medicines: list[dict]) -> tuple[list[dict], list[dict]]:
    """Up to 10: all shown. 11+: started/changed since last visit and missing-dose rows
    are never hidden; fill up to 8 in list order. Both lists keep list order."""
    if len(medicines) <= 10:
        return list(medicines), []
    shown_ids = {m["id"] for m in medicines if m["pinned"]}
    for medicine in medicines:
        if len(shown_ids) >= 8:
            break
        shown_ids.add(medicine["id"])
    shown = [m for m in medicines if m["id"] in shown_ids]
    hidden = [m for m in medicines if m["id"] not in shown_ids]
    return shown, hidden


def _person_sig(person_id: int) -> str:
    return hmac.new(g.session["token_hash"].encode("utf-8"),
                    f"home-person:{person_id}".encode("utf-8"),
                    hashlib.sha256).hexdigest()[:24]


def _sign_person(person_id: int) -> str:
    return f"{person_id}.{_person_sig(person_id)}"


def _read_person_cookie() -> int | None:
    if not g.get("session"):
        return None
    raw = request.cookies.get(PERSON_COOKIE, "")
    pid_str, sep, sig = raw.partition(".")
    pid = row_id(pid_str)
    if not sep or not pid or not sig:
        return None
    try:
        sig_bytes = sig.encode("utf-8")
    except UnicodeEncodeError:
        return None
    if not hmac.compare_digest(_person_sig(pid).encode("utf-8"), sig_bytes):
        return None
    return pid


def _default_person(persons: list, planned: list, past: list):
    if not persons:
        return None
    by_id = {person["id"]: person for person in persons}
    if planned and planned[0]["person_id"] in by_id:
        return by_id[planned[0]["person_id"]]
    if past and past[-1]["person_id"] in by_id:
        return by_id[past[-1]["person_id"]]
    return persons[0]


def _person_summary(person, label: str, iso: str, tomorrow: str,
                    follow_ups: list, past: list, planned: list,
                    details: list, buy: list) -> dict:
    pid = person["id"]
    overdue = [f for f in follow_ups if f["person_id"] == pid and f["due_date"] < iso]
    due_soon = [f for f in follow_ups if f["person_id"] == pid and f["due_date"] >= iso]
    waiting = [v for v in past if v["person_id"] == pid]
    soon_visits = [v for v in planned if v["person_id"] == pid and v["visit_date"] in (iso, tomorrow)]
    missing = [v for v in details if v["person_id"] == pid]
    buy_items = [m for m in buy if m["person_id"] == pid]
    return {
        "person": dict(person),
        "label": label,
        "overdue_follow_ups": overdue,
        "due_soon_follow_ups": due_soon,
        "waiting_visits": waiting,
        "soon_visits": soon_visits,
        "details_missing": missing,
        "buy_soon": buy_items,
        "overdue_count": len(overdue),
        "oldest_overdue": overdue[0]["due_date"] if overdue else None,
        "waiting_count": len(waiting),
        "soon_visit_count": len(soon_visits),
        "due_soon_count": len(due_soon),
        "details_count": len(missing),
        "buy_count": len(buy_items),
        "todo_count": len(due_soon) + len(waiting) + len(missing) + len(buy_items),
    }


def _cal_parts(iso_date: str) -> dict:
    when = date.fromisoformat(iso_date)
    return {
        "month": MONTHS[when.month - 1],
        "day": when.day,
        "dow": DAYS[when.weekday()],
        "year": when.year,
    }


def _with_cal(visit) -> dict:
    return {**dict(visit), "cal": _cal_parts(visit["visit_date"])}


def _chosen_context(chosen, today, past, planned, details, follow_ups, buy, finish) -> dict:
    if chosen is None:
        return {
            "person_after": [], "person_next": None, "person_later": [],
            "person_details": [], "person_follow_ups": [], "person_buy": [],
            "chosen_overdue": [], "chosen_due_soon": [],
            "panel_kind": "empty", "panel_visit": None, "panel_days": None,
            "calm_next": None, "todo_waiting": [],
            "home_medicines": [], "home_shown": [], "home_hidden": [],
            "shown_daily": [], "shown_other": [], "hidden_daily": [], "hidden_other": [],
            "last_visit": None, "since_visit": None, "since_basis": "none",
            "since_changes": [], "since_changes_display": [], "since_warning": None,
        }
    cid = chosen["id"]
    iso = today.isoformat()
    person_after = [v for v in past if v["person_id"] == cid]
    person_planned = [v for v in planned if v["person_id"] == cid]
    person_next = person_planned[0] if person_planned else None
    person_follow_ups = [f for f in follow_ups if f["person_id"] == cid]
    chosen_overdue = [f for f in person_follow_ups if f["due_date"] < iso]
    chosen_due_soon = [f for f in person_follow_ups if f["due_date"] >= iso]

    calm_next = None
    todo_waiting = []
    if person_next is not None and person_next["visit_date"] == iso:
        panel_kind = "today"
        panel_visit = _with_cal(person_next)
        panel_days = 0
        todo_waiting = person_after
    elif person_after:
        panel_kind = "after"
        panel_visit = _with_cal(person_after[-1])
        panel_days = None
        todo_waiting = person_after[:-1]
        if person_next is not None:
            calm_next = _with_cal(person_next)
    elif person_next is not None:
        panel_kind = "next"
        panel_visit = _with_cal(person_next)
        panel_days = (date.fromisoformat(person_next["visit_date"]) - today).days
    elif finish:
        panel_kind = "finish"
        panel_visit = None
        panel_days = None
    else:
        panel_kind = "none"
        panel_visit = None
        panel_days = None

    completed = completed_visits(g.store, cid)
    last_visit = dict(max(completed, key=_order)) if completed else None
    if person_next is not None:
        next_brief = build_brief(g.store, person_next)
        since_visit = next_brief["since"]
        since_basis = next_brief["basis"]
        since_changes = next_brief["changes"]
        since_changes_display = next_brief["changes_display"]
        since_warning = next_brief["warning"]
        med_tags = {m["id"]: m["tag"] for m in next_brief["medicines"] if m["tag"]}
    elif last_visit is not None:
        meds_raw, events = person_history(g.store, cid)
        entries = kept(timeline(meds_raw, events), last_visit, "same_doctor")
        since_visit = last_visit
        since_basis = "same_doctor"
        since_changes = [describe(entry) for entry in entries]
        since_changes_display = [describe(entry, fractions=True) for entry in entries]
        since_warning = _warning(unanswered(completed, last_visit))
        med_tags = {}
        for entry in entries:
            if entry["kind"] == "started":
                med_tags[entry["medicine_id"]] = "started"
            elif entry["kind"] == "changed":
                med_tags.setdefault(entry["medicine_id"], "changed")
    else:
        since_visit = None
        since_basis = "none"
        since_changes = []
        since_changes_display = []
        since_warning = None
        med_tags = {}

    raw_current = g.store.query(
        "SELECT * FROM medicines WHERE family_id=:fid AND person_id=:p AND status='current' "
        "ORDER BY name COLLATE NOCASE, id", {"p": cid})
    home_medicines = []
    for row in raw_current:
        med = with_run_out(row, today)
        tag = med_tags.get(med["id"])
        missing = not (med["pattern"] or med["units_milli"])
        cells = home_dose_cells(med["pattern"])
        med["dose_cells"] = cells
        med["cells_shown"] = [fraction(part) for part in cells] if cells else None
        med["dose"] = dose(med)
        med["dose_display"] = dose_display(med)
        med["dose_missing"] = missing
        med["tag"] = tag
        med["pinned"] = tag in ("started", "changed") or missing
        home_medicines.append(med)
    home_shown, home_hidden = split_medicines(home_medicines)

    return {
        "person_after": person_after,
        "person_next": person_next,
        "person_later": person_planned[1:],
        "person_details": [v for v in details if v["person_id"] == cid],
        "person_follow_ups": person_follow_ups,
        "person_buy": [m for m in buy if m["person_id"] == cid],
        "chosen_overdue": chosen_overdue,
        "chosen_due_soon": chosen_due_soon,
        "panel_kind": panel_kind,
        "panel_visit": panel_visit,
        "panel_days": panel_days,
        "calm_next": calm_next,
        "todo_waiting": todo_waiting,
        "home_medicines": home_medicines,
        "home_shown": home_shown,
        "home_hidden": home_hidden,
        "shown_daily": [m for m in home_shown if m["dose_cells"]],
        "shown_other": [m for m in home_shown if not m["dose_cells"]],
        "hidden_daily": [m for m in home_hidden if m["dose_cells"]],
        "hidden_other": [m for m in home_hidden if not m["dose_cells"]],
        "last_visit": last_visit,
        "since_visit": since_visit,
        "since_basis": since_basis,
        "since_changes": since_changes,
        "since_changes_display": since_changes_display,
        "since_warning": since_warning,
    }


@bp.get("/")
def home():
    from .start import next_step
    today = clock.today()
    iso = today.isoformat()
    tomorrow = (today + timedelta(days=1)).isoformat()
    soon = (today + timedelta(days=7)).isoformat()
    persons = g.store.query("SELECT * FROM persons WHERE family_id=:fid ORDER BY created_at, id")
    planned = g.store.query(VISITS + "AND v.status='planned' AND v.visit_date>=:today" + ORDER, {"today": iso})
    past = g.store.query(VISITS + "AND v.status='planned' AND v.visit_date<:today" + ORDER, {"today": iso})
    details = g.store.query(VISITS + "AND v.status='completed' AND v.details_done=0 "
                            "AND (v.doctor_said IS NULL OR v.medicines_reviewed=0)" + ORDER)
    follow_ups = g.store.query(
        "SELECT f.*, p.name AS person FROM follow_ups f "
        "JOIN persons p ON p.id=f.person_id AND p.family_id=f.family_id "
        "WHERE f.family_id=:fid AND f.done_at IS NULL AND f.due_date<=:soon ORDER BY f.due_date, f.id",
        {"soon": soon})
    medicines = [with_run_out(m, today) for m in g.store.query(
        "SELECT m.*, p.name AS person FROM medicines m JOIN persons p ON p.id=m.person_id AND p.family_id=m.family_id "
        "WHERE m.family_id=:fid AND m.status='current' AND m.stock_milli IS NOT NULL")]
    buy = sorted((m for m in medicines if m.get("buy_soon")), key=lambda m: (m["run_out"], m["name"]))
    finish = None
    if persons and g.store.family()["first_brief_at"] is None:
        finish = next_step(persons[0]["id"])

    remember = None
    if "person" in request.args:
        chosen = g.store.get("persons", request.args.get("person"))
        remember = chosen["id"]
    else:
        by_id = {person["id"]: person for person in persons}
        saved_id = _read_person_cookie()
        chosen = by_id.get(saved_id) if saved_id else None
        if chosen is None:
            chosen = _default_person(persons, planned, past)

    labels = short_names(persons)
    other_people = [
        _person_summary(person, labels[person["id"]], iso, tomorrow,
                        follow_ups, past, planned, details, buy)
        for person in persons
        if chosen is None or person["id"] != chosen["id"]
    ]
    others_overdue_total = sum(entry["overdue_count"] for entry in other_people)

    html, status = page(
        "home.html",
        persons=persons, after=past, next=planned[0] if planned else None,
        later=planned[1:], details=details, follow_ups=follow_ups, buy=buy,
        finish=finish, today=iso,
        # new variables for slice 5
        chosen=dict(chosen) if chosen is not None else None,
        chosen_name=labels[chosen["id"]] if chosen is not None else "",
        people_labels=labels,
        other_people=other_people,
        others_overdue_total=others_overdue_total,
        tomorrow=tomorrow,
        **_chosen_context(chosen, today, past, planned, details, follow_ups, buy, finish),
    )
    response = make_response(html, status)
    if remember is not None and g.get("session"):
        response.set_cookie(PERSON_COOKIE, _sign_person(remember), **auth.cookie_settings())
    return response
