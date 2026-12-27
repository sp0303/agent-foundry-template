"""The made-up adapter for tests and for trying the screens: no key, no network. It ignores
the photo and always gives this one draft. Every name in it is made up or generic."""
import copy

DRAFT = {
    "readable": True,
    "medicines": [
        {"name": "Metformin", "strength": "500 mg", "pattern": "1-0-1", "duration": "1 month"},
        {"name": "Amlodipine", "strength": "5 mg", "pattern": "1-0-0", "duration": None},
        {"name": "Pantoprazole", "strength": "40 mg", "pattern": "BD", "duration": "5 days"},
        {"name": None, "strength": "10 mg", "pattern": "0-0-1", "duration": None},
        {"name": "Calcium", "strength": None, "pattern": None, "duration": None},
    ],
    "follow_up": {"text": "Review after 2 weeks", "date": "2030-01-15"},
    "tests": ["HbA1c", "Kidney function"],
}


def read(jpeg: bytes, *, instructions: str, schema: dict, model: str, key: str, deadline: float) -> dict:
    return copy.deepcopy(DRAFT)
