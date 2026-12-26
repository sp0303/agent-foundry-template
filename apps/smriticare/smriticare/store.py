"""The one place family isolation is enforced. A FamilyStore is made for the logged-in
user's family; every read and write it offers is limited to that family.

Table and column names always come from code, never from a request."""
import sqlite3

from flask import abort

from . import clock, db
from .forms import row_id as parse_id


# Tables a family can keep adding to. MAX_RECORDS caps each one per family.
LIMITED = {"doctors", "visits", "medicines", "medicine_events", "reports", "visit_reports", "questions",
           "follow_ups", "invites"}


class RecordsFull(Exception):
    """The family already holds as many records of one kind as allowed (HTTP 409)."""


class FamilyStore:
    def __init__(self, conn: sqlite3.Connection, family_id: int, max_records: int | None = None):
        self._conn = conn
        self.family_id = family_id
        self.max_records = max_records

    def tx(self, mode: str = "IMMEDIATE"):
        return db.tx(self._conn, mode)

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
        self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
