"""Scoring for `check-slips`: how far the reading matches slips a person has typed out.
Counts only, never a name or a value from a slip (docs/task-ai.md, "Accuracy check")."""
import csv
import os

import click

from ..doctors import name_key

FIELDS = ("name", "strength", "pattern", "duration")
MIN_SLIPS = 30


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


def pair(wanted: list, read: list) -> tuple:
    """(pairs, missed, invented): by name first, then what is left in slip order."""
    pairs, left, spare = [], [], list(read)
    for row in wanted:
        match = next((other for other in spare if row["name"] and other["name"]
                      and name_key(row["name"]) == name_key(other["name"])), None)
        if match is None:
            left.append(row)
        else:
            spare.remove(match)
            pairs.append((row, match))
    pairs += list(zip(left, spare))
    return pairs, max(0, len(left) - len(spare)), max(0, len(spare) - len(left))


def score(slips: list, max_wrong: float, max_invented: int) -> tuple:
    """`slips` is [(expected rows, draft rows, or None when the slip was not read)].
    Returns (lines to print, passed). A slip that was not read does not count towards the
    30: otherwise a run in which every call failed would have nothing wrong and pass."""
    counts = {field: {"right": 0, "blank": 0, "wrong": 0} for field in FIELDS}
    total = missed = invented = dangerous = done = 0
    for wanted, read in slips:
        total += len(wanted)
        done += read is not None
        pairs, lost, extra = pair(wanted, read or [])
        missed += lost
        invented += extra
        for row, other in pairs:
            outcome = {field: "right" if _flat(row[field]) == _flat(other[field])
                       else "blank" if not other[field] else "wrong" for field in FIELDS}
            for field in FIELDS:
                counts[field][outcome[field]] += 1
            dangerous += "wrong" in (outcome["name"], outcome["strength"])
    passed = (done >= MIN_SLIPS and invented <= max_invented and total > 0
              and dangerous * 100 <= max_wrong * total)
    lines = [f"slips: {len(slips)}", f"slips read: {done}", f"expected rows: {total}"]
    lines += [f"{field}: right {c['right']}, blank {c['blank']}, wrong {c['wrong']}" for field, c in counts.items()]
    lines += [f"rows missed: {missed}", f"rows invented: {invented}",
              f"rows with a wrong name or strength: {dangerous}", "PASS" if passed else "FAIL"]
    if done < MIN_SLIPS:
        lines.append(f"Fewer than {MIN_SLIPS} slips read never passes.")
    return lines, passed
