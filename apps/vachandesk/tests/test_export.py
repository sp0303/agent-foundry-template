"""K15, the CSV and the download of everything."""
import csv
import io
import json
import zipfile

import pytest

from app import export
from conftest import approve_extra

NASTY = ["=1+1", "+91 call", "-2", "@SUM(A1)", "  =HYPERLINK(1)"]


@pytest.mark.parametrize("value", NASTY + ["\ttab", "\rcr"])
def test_safe_cell(value):
    assert export.safe_cell(value) == "'" + value


@pytest.mark.parametrize("value", ["hello", "a=b", "  spaced", "", 5, None])
def test_ordinary_cells(value):
    assert export.safe_cell(value) == value


def rows_of(data):
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))


def test_unbilled_csv(owner):
    client = owner.client(name="@client")
    project = owner.project(title="+project", client_id=client)
    for title in ("=1+1", "-minus", "  =spaced"):
        approve_extra(owner, project, title=title, price="4000", name="=approver")
    response = owner.get("/unbilled.csv")
    assert response.data.startswith(b"\xef\xbb\xbf")
    assert "attachment" in response.headers["Content-Disposition"]
    rows = rows_of(response.data)
    assert rows[0] == export.UNBILLED_HEADER
    assert len(rows) == 4
    for row in rows[1:]:
        assert row[0] == "'@client" and row[1] == "'+project" and row[2].startswith("'")
        assert row[3] == "4000.00" and row[4] == "excluding GST" and row[7] == "'=approver"
        assert row[8] == "2026-06-20"
    assert response.data.decode("utf-8-sig").splitlines()[0].startswith('"Client",')


def test_zip_of_everything(owner):
    project = owner.project(included="=formula")
    approve_extra(owner, project, title="@t")
    response = owner.get("/settings/export")
    bundle = zipfile.ZipFile(io.BytesIO(response.data))
    assert set(bundle.namelist()) == {"data.json"} | {
        f"csv/{n}.csv" for n in ("workspaces", "clients", "projects", "items", "approvals",
                                 "questions", "billings", "dead_links", "fresh_links",
                                 "set_asides", "ai_consents", "ai_pastes", "ai_drafts",
                                     "ai_workspace_days")}
    data = json.loads(bundle.read("data.json"))
    assert data["items"][0]["title"] == "@t" and data["approvals"][0]["approver_name"]
    text = b"".join(bundle.read(n) for n in bundle.namelist()).decode("utf-8")
    for secret in ("password_hash", "recovery_hash", "link_nonce", "link_hash", "form_key",
                   "csrf_token", "scrypt", "pbkdf2"):
        assert secret not in text
    assert "'=formula" in bundle.read("csv/projects.csv").decode("utf-8-sig")
    assert rows_of(bundle.read("csv/questions.csv"))[0][0] == "id"
