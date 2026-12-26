"""One row per doctor per family, matched by a normalised name and merged by hand."""
import unicodedata

from flask import Blueprint, g, request

from . import clock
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


def find_or_create(store, name: str) -> int:
    """Inside a transaction."""
    key = name_key(name)
    row = store.one("SELECT id FROM doctors WHERE family_id=:fid AND name_key=:k", {"k": key})
    return row["id"] if row else store.insert("doctors", name=name, name_key=key, created_at=clock.now())


def prune(store) -> None:
    """Inside a transaction: drop doctors no visit points to."""
    store.execute("DELETE FROM doctors WHERE family_id=:fid AND NOT EXISTS "
                  "(SELECT 1 FROM visits v WHERE v.doctor_id=doctors.id AND v.family_id=doctors.family_id)")


def known(store) -> list:
    """Doctors with the specialty and place of each one's latest visit."""
    return store.query(
        "SELECT d.id, d.name, "
        "(SELECT specialty FROM visits v WHERE v.doctor_id=d.id AND v.family_id=d.family_id "
        " ORDER BY visit_date DESC, v.id DESC LIMIT 1) AS specialty, "
        "(SELECT place FROM visits v WHERE v.doctor_id=d.id AND v.family_id=d.family_id "
        " ORDER BY visit_date DESC, v.id DESC LIMIT 1) AS place, "
        "(SELECT COUNT(*) FROM visits v WHERE v.doctor_id=d.id AND v.family_id=d.family_id) AS visits "
        "FROM doctors d WHERE d.family_id=:fid ORDER BY d.name COLLATE NOCASE")


@bp.get("/doctors")
def index():
    return page("doctors.html", doctors=known(g.store))


@bp.route("/doctors/<int:doctor_id>/edit", methods=["GET", "POST"])
def edit(doctor_id):
    doctor = g.store.get("doctors", doctor_id)
    values, errors, offer, status = {"name": doctor["name"]}, {}, None, 200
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
        name = form.text("name", required=True)
        status = 400
        if not form.errors:
            key = name_key(name)
            with g.store.tx():
                other = g.store.one("SELECT * FROM doctors WHERE family_id=:fid AND name_key=:k AND id<>:d",
                                    {"k": key, "d": doctor_id})
                if other is None:
                    g.store.update("doctors", doctor_id, name=name, name_key=key)
            if other is None:
                return saved("flash.saved", "doctors.index")
            offer, status = other, 409
            form.errors["name"] = t("doctor.error.taken", name=other["name"])
        errors = form.errors
    others = [d for d in known(g.store) if d["id"] != doctor_id]
    return page("doctor_form.html", status, doctor=doctor, others=others, values=values, errors=errors,
                offer=offer)
