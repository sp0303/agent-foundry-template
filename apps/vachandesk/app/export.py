"""CSV writing and the download of everything."""
import csv
import io
import json
import os
import re
import zipfile

from . import clock, drafting, money
from .store import READ_AS

EXPORTED = {
    "clients": "id", "projects": "id", "items": "id", "approvals": "item_id",
    "questions": "id", "billings": "item_id", "dead_links": "item_id, cut_at", "fresh_links": "item_id, created_at",
    "set_asides": "item_id", "ai_consents": "id", "ai_pastes": "id", "ai_drafts": "item_id",
    "ai_workspace_days": "day",
}
# Hashes, nonces and form keys stay out; sessions are not exported at all.
LEFT_OUT = {"password_hash", "recovery_hash", "link_nonce", "link_hash", "form_key"}


LOCK_NAME = re.compile(r"export-(\d+)\.lock")  # one download at a time for each workspace


def lock_path(data_dir, workspace_id):
    return os.path.join(data_dir, f"export-{workspace_id}.lock")


def safe_cell(value):
    """A spreadsheet must never run a text cell as a formula."""
    if not isinstance(value, str):
        return value
    if value[:1] in ("\t", "\r") or value.lstrip()[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def _writer(out):
    return csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\r\n")


def _cells(row):
    return [safe_cell("" if cell is None else cell) for cell in row]


def to_csv(header, rows):
    out = io.StringIO()
    writer = _writer(out)
    writer.writerow(header)
    for row in rows:
        writer.writerow(_cells(row))
    return ("\ufeff" + out.getvalue()).encode("utf-8")


UNBILLED_HEADER = ["Client", "Project", "Extra", "Amount (INR)", "GST", "Days",
                   "Confirmation", "Approved by", "Date", "Billing note"]


def unbilled_csv(rows):
    return to_csv(UNBILLED_HEADER, [
        [r["client"], r["project"], r["title"], money.plain(r["price_paise"]), r["gst"],
         r["days"], r["confirmation"], r["approved_by"], r["date"],
         r["billing_note"]] for r in rows])


def _clean(row):
    return {k: v for k, v in row.items() if k not in LEFT_OUT}


def _rows(store, table):
    """One row at a time, so a large download is never held in memory."""
    if table == "workspaces":
        yield _clean(store.workspace())
        return
    params = {}
    if table == "ai_pastes":  # text past its seven days is gone, cleaned up or not
        params["kept"] = clock.now() - drafting.TEXT_KEPT
    for row in store.each(f"SELECT * FROM {READ_AS.get(table, table)} "
                          f"WHERE workspace_id=:wid ORDER BY {EXPORTED[table]}", params):
        if table == "ai_pastes" and row["started_at"] <= params["kept"]:
            row["text"] = None
        yield _clean(row)


def _write_json(out, store, tables):
    out.write("{")
    for n, table in enumerate(tables):
        out.write(("," if n else "") + f"\n{json.dumps(table)}: [")
        for m, row in enumerate(_rows(store, table)):
            out.write(("," if m else "") + "\n" + json.dumps(row, ensure_ascii=False, indent=2))
        out.write("\n]")
    out.write("\n}\n")


def archive(store, target):
    """Write a ZIP with data.json and one CSV per table. Call inside a read transaction."""
    tables = ["workspaces", *EXPORTED]
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as bundle:
        with bundle.open("data.json", "w") as raw, io.TextIOWrapper(raw, "utf-8", newline="") as out:
            _write_json(out, store, tables)
        for table in tables:
            names = [name for name in _columns(store, table) if name not in LEFT_OUT]
            with bundle.open(f"csv/{table}.csv", "w") as raw, \
                    io.TextIOWrapper(raw, "utf-8", newline="") as out:
                out.write("\ufeff")
                writer = _writer(out)
                writer.writerow(names)
                for row in _rows(store, table):
                    writer.writerow(_cells(row[name] for name in names))


def _columns(store, table):
    return [r["name"] for r in store.query(
        "SELECT name FROM pragma_table_info(:table) WHERE :wid IS NOT NULL",
        {"table": READ_AS.get(table, table)})]
