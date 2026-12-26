"""No silent overwrites (architecture.md 5.8).

An edit form carries the values it was opened with in a hidden `base` field. If the record
no longer holds them when the form comes back, nothing is saved: the form is shown again
with who changed what, what was typed, and the other person's values in every field that
was left alone. Saving again is then a choice. Works without JavaScript."""
import json

from flask import g

from . import clock
from .forms import clean
from .text import t


def snapshot(values: dict) -> str:
    return json.dumps({key: "" if value is None else str(value) for key, value in values.items()},
                      ensure_ascii=False, sort_keys=True)


def read_base(data) -> dict | None:
    try:
        base = json.loads(data.get("base") or "")
    except (ValueError, RecursionError):
        return None
    if not isinstance(base, dict) or not all(isinstance(value, str) for value in base.values()):
        return None  # hand-edited: the save becomes a conflict
    return base


def merge(base: dict, current: dict, submitted, together=()) -> dict:
    """What to show again: typed values, and the present ones where nothing was typed.
    Fields in a `together` group are taken as one, so two doses are never mixed."""
    values = {key: submitted[key] for key in submitted}
    groups = [tuple(group) for group in together]
    grouped = {key for group in groups for key in group}
    groups += [(key,) for key in current if key not in grouped]
    for group in groups:
        if all((clean(submitted.get(key), multiline=True) or "") == base.get(key, "") for key in group):
            values.update({key: current[key] for key in group if key in current})
    return values


def touch(store, kind: str, row_id: int) -> None:
    """Inside a transaction: remember who saved a shared record."""
    store.execute("INSERT OR REPLACE INTO edits (family_id, kind, row_id, by_name, at) "
                  "VALUES (:fid, :k, :r, :by, :at)",
                  {"k": kind, "r": row_id, "by": g.user["display_name"], "at": clock.now()})


def editor(store, kind: str, row_id: int) -> str:
    row = store.one("SELECT by_name FROM edits WHERE family_id=:fid AND kind=:k AND row_id=:r",
                    {"k": kind, "r": row_id})
    return row["by_name"] if row else t("conflict.someone")


def check(store, kind: str, row_id: int, current: dict, mine: dict, submitted, labels: dict,
          show=None) -> dict | None:
    """Inside a transaction. None means it is safe to save `mine` over `current`; otherwise
    what the page needs to explain the conflict. Every value is a form string."""
    current = {key: "" if value is None else str(value) for key, value in current.items()}
    mine = {key: "" if value is None else str(value) for key, value in mine.items()}
    base = read_base(submitted)
    if current in (base, mine):
        return None
    base = base or {}
    words = show or (lambda key, value: value)
    rows = [{"label": t(label), "theirs": words(key, current[key]) or t("conflict.empty"),
             "mine": (words(key, mine[key]) or t("conflict.empty")) if mine[key] not in (base.get(key), current[key])
             else None}
            for key, label in labels.items() if current[key] != base.get(key)]
    return {"by": editor(store, kind, row_id), "rows": rows, "base": snapshot(current),
            "values": merge(base, current, submitted)}
