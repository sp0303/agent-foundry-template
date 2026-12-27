"""The one place family isolation is enforced. A FamilyStore is made for the logged-in
user's family; every read and write it offers is limited to that family.

Table and column names always come from code, never from a request."""
from flask import abort
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from . import clock, db
from .forms import row_id as parse_id


# Tables a family can keep adding to. MAX_RECORDS caps each one per family.
LIMITED = {"doctors", "visits", "medicines", "medicine_events", "reports", "visit_reports", "questions",
           "follow_ups", "invites", "ai_consents"}
# A read still "running" after this long belongs to a request that died. A draft is kept this long.
DEAD_AFTER = 90
DRAFT_LIFE = 7 * 86400


class RecordsFull(Exception):
    """The family already holds as many records of one kind as allowed (HTTP 409)."""


class _MonthFull(Exception):
    pass


def count_month(month: str, limit: int, database=None) -> bool:
    """Count one read against the service's month atomically, only if below limit."""
    if limit <= 0:
        return False
    database = database if database is not None else db.mongo()
    col = database["ai_months"]
    try:
        doc = col.find_one_and_update(
            {"_id": month, "reads": {"$lt": limit}},
            {"$inc": {"reads": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return doc is not None
    except DuplicateKeyError:
        return col.update_one(
            {"_id": month, "reads": {"$lt": limit}},
            {"$inc": {"reads": 1}},
        ).matched_count == 1


def refund_month(month: str, database=None) -> None:
    """Give back one read against the service's month, never going below zero."""
    database = database if database is not None else db.mongo()
    database["ai_months"].update_one(
        {"_id": month, "reads": {"$gt": 0}},
        {"$inc": {"reads": -1}},
    )


class FamilyStore:
    def __init__(self, family_id: int, max_records: int | None = None):
        self.family_id = family_id
        self.max_records = max_records

    @property
    def _conn(self):
        return db.get()

    def tx(self, write: bool = True):
        return db.tx(self.family_id, write=write)

    def find(self, table: str, row_id):
        if not parse_id(str(row_id)):
            return None
        return self._conn.execute(f"SELECT * FROM {table} WHERE id=? AND family_id=?",
                                  (row_id, self.family_id)).fetchone()

    def get(self, table: str, row_id):
        row = self.find(table, row_id)
        if row is None:
            abort(404)
        return row

    def insert(self, table: str, **values) -> int:
        if table in LIMITED and self.max_records is not None:
            held = self._conn.execute(f"SELECT COUNT(*) FROM {table} WHERE family_id=?",
                                      (self.family_id,)).fetchone()[0]
            if held >= self.max_records:
                raise RecordsFull()
        values["family_id"] = self.family_id
        columns = ", ".join(values)
        marks = ", ".join("?" * len(values))
        return self._conn.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})",
                                  tuple(values.values())).lastrowid

    def update(self, table: str, row_id, **values) -> None:
        columns = ", ".join(f"{name}=?" for name in values)
        cursor = self._conn.execute(f"UPDATE {table} SET {columns} WHERE id=? AND family_id=?",
                                    (*values.values(), row_id, self.family_id))
        if not cursor.rowcount:
            abort(404)

    def delete(self, table: str, row_id) -> None:
        cursor = self._conn.execute(f"DELETE FROM {table} WHERE id=? AND family_id=?",
                                    (row_id, self.family_id))
        if not cursor.rowcount:
            abort(404)

    def _run(self, sql: str, params: dict | None):
        if ":fid" not in sql:
            raise ValueError("a family query must be limited by :fid")
        return self._conn.execute(sql, {**(params or {}), "fid": self.family_id})

    def query(self, sql: str, params: dict | None = None) -> list:
        return self._run(sql, params).fetchall()

    def one(self, sql: str, params: dict | None = None):
        return self._run(sql, params).fetchone()

    def execute(self, sql: str, params: dict | None = None) -> int:
        """A conditional write; returns the number of rows changed."""
        return self._run(sql, params).rowcount

    def family(self):
        return self._conn.execute("SELECT * FROM families WHERE id=?", (self.family_id,)).fetchone()

    def rename_family(self, name: str) -> None:
        self._conn.execute("UPDATE families SET name=? WHERE id=?", (name, self.family_id))

    def stamp(self, column: str) -> None:
        """Set an operator-count time on the family once."""
        self._conn.execute(f"UPDATE families SET {column}=? WHERE id=? AND {column} IS NULL",
                           (clock.now(), self.family_id))

    def stamp_brief(self, visit_id: int) -> None:
        """Note the first brief opened, and the first brief of a different visit."""
        family = self.family()
        if family["first_brief_at"] is None:
            with self.tx():
                self._conn.execute(
                    "UPDATE families SET first_brief_at=?, first_brief_visit_id=? "
                    "WHERE id=? AND first_brief_at IS NULL", (clock.now(), visit_id, self.family_id))
        elif family["second_visit_brief_at"] is None and family["first_brief_visit_id"] != visit_id:
            with self.tx():
                self.stamp("second_visit_brief_at")

    def use_form(self, key: str) -> bool:
        """Inside a transaction: record a form key. False means this form was already saved."""
        cursor = self._conn.execute("INSERT OR IGNORE INTO used_forms (family_id, key, at) VALUES (?,?,?)",
                                    (self.family_id, key, clock.now()))
        return cursor.rowcount == 1

    def delete_family(self) -> None:
        """Inside a transaction. Persons first, then the family row, which cascades."""
        self._conn.execute("DELETE FROM persons WHERE family_id=?", (self.family_id,))
        self._conn.execute("DELETE FROM families WHERE id=?", (self.family_id,))

    def checkpoint(self) -> None:
        pass

    # --- reading a prescription photo -------------------------------------

    def ai_consent(self):
        """The family's consent in force, whatever it says, or None."""
        return self._conn.execute("SELECT * FROM ai_consents WHERE family_id=? AND withdrawn_at IS NULL",
                                  (self.family_id,)).fetchone()

    def opted_in(self, notice: dict) -> bool:
        """`notice` holds the company, country, retention and version in force now."""
        consent = self.ai_consent()
        return consent is not None and all(consent[key] == value for key, value in notice.items())

    def turn_ai_on(self, notice: dict, by: str) -> None:
        """Inside a transaction. An outdated consent goes, and its drafts with it."""
        if not self.opted_in(notice):
            self.turn_ai_off(by)
            self.insert("ai_consents", **notice, given_by=by, given_at=clock.now())

    def turn_ai_off(self, by: str) -> None:
        """Inside a transaction."""
        self._conn.execute("UPDATE ai_consents SET withdrawn_by=?, withdrawn_at=? "
                           "WHERE family_id=? AND withdrawn_at IS NULL", (by, clock.now(), self.family_id))
        self._conn.execute("DELETE FROM slip_reads WHERE family_id=?", (self.family_id,))

    def slip_read(self, report_id: int):
        """The draft or the read in progress for a report, unless it has expired."""
        now = clock.now()
        return self.one("SELECT * FROM slip_reads WHERE family_id=:fid AND report_id=:r AND started_at > "
                        "CASE status WHEN 'running' THEN :dead ELSE :old END",
                        {"r": report_id, "dead": now - DEAD_AFTER, "old": now - DRAFT_LIFE})

    def reserve_read(self, report_id: int, notice: dict, family_limit: int, month_limit: int) -> tuple:
        """Count a read and mark it running: ("run", id, day, month), or ("off" | "exists" |
        "family_limit" | "month_limit",)."""
        today = clock.today()
        day, month = today.isoformat(), today.strftime("%Y-%m")
        counted = False
        try:
            with self.tx():
                if not self.opted_in(notice):
                    return ("off",)
                if self.slip_read(report_id) is not None:
                    return ("exists",)
                used = self.one("SELECT reads FROM ai_family_days WHERE family_id=:fid AND day=:d", {"d": day})
                if used and used["reads"] >= family_limit:
                    return ("family_limit",)
                self._conn.execute("INSERT INTO ai_family_days (family_id, day, reads) VALUES (?,?,1) "
                                   "ON CONFLICT (family_id, day) DO UPDATE SET reads=reads+1",
                                   (self.family_id, day))
                self.execute("DELETE FROM slip_reads WHERE family_id=:fid AND report_id=:r", {"r": report_id})
                read_id = self.insert("slip_reads", report_id=report_id, status="running", started_at=clock.now())
                if not count_month(month, month_limit):
                    raise _MonthFull()
                counted = True
        except _MonthFull:
            return ("month_limit",)
        except BaseException:
            if counted:
                refund_month(month)
            raise
        return ("run", read_id, day, month)

    def finish_read(self, read_id: int, draft: str) -> bool:
        """False: opted out, deleted or replaced meanwhile, so the answer is thrown away."""
        with self.tx():
            return self.execute("UPDATE slip_reads SET status='unconfirmed', draft=:d "
                                "WHERE family_id=:fid AND id=:i AND status='running'",
                                {"d": draft, "i": read_id}) == 1

    def release_read(self, read_id: int, refund: tuple | None = None) -> None:
        """Forget a failed read. `refund` is (day, month) when nothing was sent."""
        with self.tx():
            self.execute("DELETE FROM slip_reads WHERE family_id=:fid AND id=:i AND status='running'",
                         {"i": read_id})
            if refund:
                self._conn.execute(
                    "UPDATE ai_family_days SET reads=reads-1 WHERE family_id=? AND day=? AND reads>0",
                    (self.family_id, refund[0]),
                )
        if refund:
            refund_month(refund[1])

    def take_draft(self, report_id: int, read_id: int) -> bool:
        """Inside a transaction: remove the draft a confirm form was made from."""
        return self.execute("DELETE FROM slip_reads WHERE family_id=:fid AND id=:i AND report_id=:r "
                            "AND status='unconfirmed' AND started_at > :old",
                            {"i": read_id, "r": report_id, "old": clock.now() - DRAFT_LIFE}) == 1

    def discard_draft(self, report_id: int) -> None:
        with self.tx():
            self.execute("DELETE FROM slip_reads WHERE family_id=:fid AND report_id=:r "
                         "AND status='unconfirmed'", {"r": report_id})
