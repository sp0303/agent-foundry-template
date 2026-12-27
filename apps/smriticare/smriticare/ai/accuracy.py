"""Scoring for `check-slips`: how far the reading matches slips a person has typed out.
Counts only, never a name or a value from a slip (docs/task-ai.md, "Accuracy check")."""
import csv
import os
from fractions import Fraction

import click

from ..doctors import name_key
from ..medicines import timing

FIELDS = ("name", "strength", "pattern", "duration")
MIN_SLIPS = 30
MAX_UNREAD_PERCENT = 10


def expected(folder: str) -> dict:
    """expected.csv as {file: [rows in slip order]}."""
    path = os.path.join(folder, "expected.csv")
    slips: dict = {}
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if not set(("file", *FIELDS)) <= set(reader.fieldnames or ()):
                raise click.ClickException("expected.csv needs the columns file," + ",".join(FIELDS))
            for row in reader:
                name = (row["file"] or "").strip()
                if not name or os.path.basename(name) != name:
                    raise click.ClickException("each file in expected.csv is a file name in that folder")
                slips.setdefault(name, []).append({field: (row[field] or "").strip() for field in FIELDS})
    except OSError:
        raise click.ClickException("cannot open expected.csv in that folder") from None
    return slips


def _flat(value) -> str:
    return "".join((value or "").split()).casefold()


def _agrees(row: dict, other: dict) -> bool:
    """True when strength or timing is given in both rows and matches. A blank never agrees."""
    strength, other_strength = _flat(row["strength"]), _flat(other["strength"])
    if strength and other_strength and strength == other_strength:
        return True
    pattern, other_pattern = timing(row["pattern"]), timing(other["pattern"])
    return pattern is not None and other_pattern is not None and pattern == other_pattern


def pair(wanted: list, read: list) -> tuple:
    """(pairs, missed, invented): by name first, then leftovers in slip order where strength
    or timing agrees."""
    pairs, left, spare = [], [], list(read)
    for row in wanted:
        match = next((other for other in spare if row["name"] and other["name"]
                      and name_key(row["name"]) == name_key(other["name"])), None)
        if match is None:
            left.append(row)
        else:
            spare.remove(match)
            pairs.append((row, match))
    missed = 0
    for row in left:
        match = next((other for other in spare if _agrees(row, other)), None)
        if match is None:
            missed += 1
        else:
            spare.remove(match)
            pairs.append((row, match))
    return pairs, missed, len(spare)


def score(slips: list, max_wrong: float, max_invented: int, max_missed: float = 5.0) -> tuple:
    """`slips` is [(expected rows, draft rows, or None when the slip was not read)].
    Returns (lines to print, passed). A slip that was not read counts in no percentage and in
    no expected rows: otherwise a run in which every call failed would have nothing wrong."""
    counts = {field: {"right": 0, "blank": 0, "wrong": 0} for field in FIELDS}
    total = missed = invented = dangerous = done = 0
    for wanted, read in slips:
        if read is None:
            continue
        done += 1
        total += len(wanted)
        pairs, lost, extra = pair(wanted, read)
        missed += lost
        invented += extra
        for row, other in pairs:
            outcome = {}
            for field in FIELDS:
                if field == "pattern":
                    want, got = timing(row[field]), timing(other[field])
                    outcome[field] = "right" if want == got else "blank" if got is None else "wrong"
                else:
                    outcome[field] = ("right" if _flat(row[field]) == _flat(other[field])
                                      else "blank" if not _flat(other[field]) else "wrong")
            for field in FIELDS:
                counts[field][outcome[field]] += 1
            dangerous += "wrong" in (outcome["name"], outcome["strength"], outcome["pattern"])
    unread = len(slips) - done
    enough = done >= MIN_SLIPS
    unread_ok = bool(slips) and unread * 100 <= MAX_UNREAD_PERCENT * len(slips)
    invented_ok = invented <= max_invented
    missed_ok = total > 0 and missed * 100 <= Fraction(str(max_missed)) * total
    wrong_ok = total > 0 and dangerous * 100 <= Fraction(str(max_wrong)) * total
    passed = enough and unread_ok and invented_ok and missed_ok and wrong_ok
    lines = [f"slips: {len(slips)}", f"slips read: {done}", f"slips not read: {unread}", f"expected rows: {total}"]
    lines += [f"{field}: right {c['right']}, blank {c['blank']}, wrong {c['wrong']}" for field, c in counts.items()]
    lines += [f"rows missed: {missed}", f"rows invented: {invented}",
              f"rows with a wrong name, strength or timing: {dangerous}", "PASS" if passed else "FAIL"]
    if not enough:
        lines.append(f"Fewer than {MIN_SLIPS} slips read never passes.")
    if not unread_ok and slips:
        lines.append(f"More than {MAX_UNREAD_PERCENT}% of slips were not read.")
    if not missed_ok and total > 0:
        lines.append(f"More than {max_missed:g}% of expected rows were missed.")
    return lines, passed
