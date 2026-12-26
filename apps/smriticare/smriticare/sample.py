"""The public sample brief: a fictional family, dated relative to today, shaped like
the result of brief.build_brief. It never touches the database."""
from datetime import timedelta

from . import clock
from .brief import describe
from .text import t


def sample_brief() -> dict:
    today = clock.today()

    def ago(days: int) -> str:
        return (today - timedelta(days=days)).isoformat()

    visit_day = today + timedelta(days=9)

    def medicine(number, key, strength, pattern, doctor_key, tag=None):
        return {"id": number, "name": t(f"sample.med.{key}"), "strength": strength, "pattern": pattern,
                "units_milli": None, "purpose": t(f"sample.purpose.{key}"),
                "prescriber": t(f"sample.doctor.{doctor_key}"), "tag": tag}

    medicines = [
        medicine(1, "metformin", "500 mg", "1-0-1", "menon"),
        medicine(2, "telmisartan", "40 mg", "1-0-0", "qureshi"),
        medicine(3, "amlodipine", "5 mg", "0-0-1", "qureshi", "changed"),
        medicine(4, "atorvastatin", "10 mg", "0-0-1", "qureshi"),
        medicine(5, "levothyroxine", "50 mcg", "1-0-0", "menon"),
        medicine(6, "calcium", "500 mg", "0-1-0", "rao"),
        medicine(7, "b12", "1500 mcg", "0-1-0", "menon", "started"),
        medicine(8, "paracetamol", "500 mg", t("dose.if_needed"), "rao"),
    ]

    def change(kind, key, days, reason=None, frm=None, to=None, purpose=None):
        return describe({"kind": kind, "name": t(f"sample.med.{key}"), "date": ago(days), "frm": frm, "to": to,
                         "reason": t(reason) if reason else None, "purpose": purpose})

    strength = lambda value, pattern: {"strength": value, "pattern": pattern, "units_milli": None}
    changes = [
        change("stopped", "glimepiride", 36, "sample.reason.glimepiride", frm=strength("1 mg", "1-0-0")),
        change("started", "b12", 36, to=strength("1500 mcg", "0-1-0"), purpose=t("sample.purpose.b12")),
        change("changed", "amlodipine", 53, "sample.reason.amlodipine",
               frm=strength("2.5 mg", "0-0-1"), to=strength("5 mg", "0-0-1")),
    ]
    reports = [(1, "hba1c", 6, "blood"), (2, "kidney", 6, "blood"), (3, "b12", 46, "blood"),
               (4, "ecg", 61, "heart"), (5, "prescription", 83, "prescription")]
    return {
        "person": {"name": t("sample.person"), "birth_year": today.year - 68, "sex": "female",
                   "blood_group": "B+", "allergies": t("sample.allergies"), "conditions": t("sample.conditions")},
        "age": 68,
        "visit": {"id": None, "doctor": t("sample.doctor.menon"), "specialty": t("sample.specialty"),
                  "place": t("sample.place"), "visit_date": visit_day.isoformat(), "visit_time": "11:30",
                  "reason": t("sample.reason"), "tell_doctor": t("sample.tell")},
        "basis": "same_doctor",
        "since": {"visit_date": ago(83), "doctor": t("sample.doctor.menon")},
        "changes": changes,
        "warning": None,
        "medicines": medicines,
        "questions": [{"text": t(f"sample.question.{n}")} for n in range(1, 6)],
        "reports": [{"id": n, "title": t(f"sample.report.{key}"), "report_date": ago(days), "kind": kind}
                    for n, key, days, kind in reports],
        "prepared": clock.now(),
    }
