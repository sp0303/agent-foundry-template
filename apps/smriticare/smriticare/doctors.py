"""One row per doctor per family, matched by a normalised name and merged by hand."""
import unicodedata
from collections import Counter

from flask import Blueprint, g, request

from . import clock, versions
from .forms import Form, clean
from .text import t
from .web import page, saved

bp = Blueprint("doctors", __name__)

TITLES = ("dr", "doctor", "डॉ")


def name_key(name: str) -> str:
    """'Dr. Menon' and 'menon' give the same key; 'Sudha Menon' does not."""
    text = unicodedata.normalize("NFC", name).casefold()
    # Punctuation and symbols become spaces; combining marks (Hindi vowels) stay.
    words = "".join(" " if unicodedata.category(c)[0] in "PSZC" else c for c in text).split()
    if len(words) > 1 and words[0] in TITLES:
        words = words[1:]
    return " ".join(words) or text.strip()


# Two doctors may share a name. The stored key is then "sharma", "sharma#2", and so on
# ("#" is punctuation, so no typed name can produce it).

def base_key(key: str) -> str:
    return key.split("#")[0]


class SameName(Exception):
    """A typed name fits a known doctor but the details do not, or fits several (HTTP 409)."""

    def __init__(self, name: str, matches: list):
        super().__init__("same name")
        self.name, self.matches = name, matches


def _differs(doctor, specialty: str | None, place: str | None) -> bool:
    if (specialty or place) and not (doctor["specialty"] or doctor["place"]):
        return True  # nothing recorded to compare with: ask
    return any(typed and doctor[field] and typed.casefold() != doctor[field].casefold()
               for field, typed in (("specialty", specialty), ("place", place)))


def find_or_create(store, name: str, specialty: str | None = None, place: str | None = None,
                   choice: str | None = None) -> int:
    """Inside a transaction. Never merges two doctors without being sure; raises SameName."""
    key = name_key(name)
    matches = [d for d in known(store) if base_key(d["name_key"]) == key]
    if matches:
        for doctor in matches:
            if choice == str(doctor["id"]):  # "same": fill in what was not recorded
                store.execute("UPDATE visits SET specialty=COALESCE(specialty, :s), place=COALESCE(place, :p) "
                              "WHERE family_id=:fid AND doctor_id=:d",
                              {"s": specialty, "p": place, "d": doctor["id"]})
                return doctor["id"]
        if choice != "different":
            fitting = [d for d in matches if not _differs(d, specialty, place)]
            if len(matches) > 1:  # only a detail that was typed can tell them apart
                fitting = [d for d in fitting if (specialty and d["specialty"]) or (place and d["place"])]
            if len(fitting) == 1:
                return fitting[0]["id"]
            raise SameName(name, matches)
        taken = max(int(d["name_key"].partition("#")[2] or 1) for d in matches)
        key = f"{key}#{taken + 1}"
    return store.insert("doctors", name=name, name_key=key, created_at=clock.now())


def prune(store) -> None:
    """Inside a transaction: drop doctors no visit points to."""
    store.execute("DELETE FROM doctors WHERE family_id=:fid AND NOT EXISTS "
                  "(SELECT 1 FROM visits v WHERE v.doctor_id=doctors.id AND v.family_id=doctors.family_id)")


def known(store) -> list:
    """Doctors with the specialty and place of each one's latest visit."""
    rows = [dict(row) for row in store.query(
        "SELECT d.id, d.name, d.name_key, "
        "(SELECT specialty FROM visits v WHERE v.doctor_id=d.id AND v.family_id=d.family_id "
        " ORDER BY visit_date DESC, v.id DESC LIMIT 1) AS specialty, "
        "(SELECT place FROM visits v WHERE v.doctor_id=d.id AND v.family_id=d.family_id "
        " ORDER BY visit_date DESC, v.id DESC LIMIT 1) AS place, "
        "(SELECT COUNT(*) FROM visits v WHERE v.doctor_id=d.id AND v.family_id=d.family_id) AS visits "
        "FROM doctors d WHERE d.family_id=:fid ORDER BY d.name COLLATE NOCASE, d.id")]
    shared = Counter(base_key(row["name_key"]) for row in rows)
    for row in rows:  # tell namesakes apart wherever a doctor is chosen
        detail = row["specialty"] or row["place"]
        namesake = shared[base_key(row["name_key"])] > 1
        row["label"] = f"{row['name']} ({detail})" if namesake and detail else row["name"]
    return rows


@bp.get("/doctors")
def index():
    return page("doctors.html", doctors=known(g.store))


@bp.route("/doctors/<int:doctor_id>/edit", methods=["GET", "POST"])
def edit(doctor_id):
    doctor = g.store.get("doctors", doctor_id)
    values, errors, offer, status = {"name": doctor["name"]}, {}, None, 200
    conflict, base = None, versions.snapshot({"name": doctor["name"]})
    if request.method == "POST":
        values = request.form
        merge = clean(request.form.get("merge"))
        if merge:
            target = g.store.get("doctors", merge)
            if target["id"] != doctor_id:
                with g.store.tx():
                    g.store.execute("UPDATE visits SET doctor_id=:t WHERE family_id=:fid AND doctor_id=:d",
                                    {"t": target["id"], "d": doctor_id})
                    g.store.delete("doctors", doctor_id)
                return saved("flash.doctor_merged", "doctors.index")
        form = Form(request.form)
        name = form.name("name")
        status, base = 400, request.form.get("base", base)
        if not form.errors:
            key, other = name_key(name), None
            with g.store.tx():
                doctor = g.store.get("doctors", doctor_id)
                conflict = versions.check(g.store, "doctors", doctor_id, {"name": doctor["name"]}, {"name": name},
                                          request.form, {"name": "doctor.name"})
                if conflict is None:
                    if key == base_key(doctor["name_key"]):
                        key = doctor["name_key"]  # the same name keeps its place among namesakes
                    else:
                        other = g.store.one("SELECT * FROM doctors WHERE family_id=:fid AND name_key=:k AND id<>:d",
                                            {"k": key, "d": doctor_id})
                    if other is None:
                        g.store.update("doctors", doctor_id, name=name, name_key=key)
                        versions.touch(g.store, "doctors", doctor_id)
            if conflict:
                values, base, status = conflict["values"], conflict["base"], 409
            elif other is None:
                return saved("flash.saved", "doctors.index")
            else:
                offer, status = other, 409
                form.errors["name"] = t("doctor.error.taken", name=other["name"])
        errors = form.errors
    others = [d for d in known(g.store) if d["id"] != doctor_id]
    return page("doctor_form.html", status, doctor=doctor, others=others, values=values, errors=errors,
                offer=offer, base=base, conflict=conflict)
