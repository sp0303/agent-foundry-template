"""CSV writing and the download of everything."""
import csv
import io
import json
import zipfile

from . import money

EXPORTED = {
    "clients": "id", "projects": "id", "items": "id", "approvals": "item_id",
    "questions": "id", "billings": "item_id",
}
# Hashes, nonces and form keys stay out; sessions are not exported at all.
LEFT_OUT = {"password_hash", "recovery_hash", "link_nonce", "link_hash", "form_key"}


def safe_cell(value):
    """A spreadsheet must never run a text cell as a formula."""
    if not isinstance(value, str):
        return value
    if value.lstrip(" ")[:1] in ("=", "+", "-", "@") or value[:1] in ("\t", "\r") \
            or value.lstrip()[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def to_csv(header, rows):
    out = io.StringIO()
    writer = csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow([safe_cell("" if cell is None else cell) for cell in row])
    return ("\ufeff" + out.getvalue()).encode("utf-8")


UNBILLED_HEADER = ["Client", "Project", "Extra", "Amount (INR)", "GST", "Days",
                   "Confirmation", "Approved by", "Date"]


def unbilled_csv(rows):
    return to_csv(UNBILLED_HEADER, [
        [r["client"], r["project"], r["title"], money.plain(r["price_paise"]), r["gst"],
         r["days"], r["confirmation"], r["approved_by"], r["date"]] for r in rows])


def _clean(row):
    return {k: v for k, v in row.items() if k not in LEFT_OUT}


def archive(store):
    """A ZIP with data.json and one CSV per table. Call inside a read transaction."""
    tables = {"workspaces": [_clean(store.workspace())]}
    columns = {}
    for table, order in EXPORTED.items():
        rows = store.query(f"SELECT * FROM {table} WHERE workspace_id=:wid ORDER BY {order}")
        tables[table] = [_clean(r) for r in rows]
    for table in tables:
        columns[table] = [name for name in _columns(store, table) if name not in LEFT_OUT]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr("data.json", json.dumps(tables, ensure_ascii=False, indent=2))
        for table, rows in tables.items():
            bundle.writestr(f"csv/{table}.csv",
                            to_csv(columns[table], [[r[c] for c in columns[table]] for r in rows]))
    return out.getvalue()


def _columns(store, table):
    return [r["name"] for r in store.query(
        "SELECT name FROM pragma_table_info(:table) WHERE :wid IS NOT NULL", {"table": table})]
