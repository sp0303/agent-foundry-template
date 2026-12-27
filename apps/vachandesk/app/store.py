"""Every read and write of workspace data goes through here, scoped to one workspace."""
from flask import abort

TABLES = {"clients", "projects", "items", "approvals", "questions", "billings", "dead_links",
          "fresh_links", "set_asides", "sessions", "ai_consents", "ai_pastes", "ai_drafts"}
# Items are read through a view in which a set-aside answer is neither a yes nor a no.
READ_AS = {"items": "items_now"}
KEYS = {"set_asides": "item_id", "approvals": "item_id", "billings": "item_id", "dead_links": "link_hash",
        "fresh_links": "link_hash", "sessions": "token_hash", "ai_drafts": "item_id"}


class WorkspaceStore:
    def __init__(self, conn, workspace_id):
        self.conn = conn
        self.workspace_id = workspace_id

    @staticmethod
    def _table(table):
        if table not in TABLES:
            raise ValueError("unknown table")
        return table

    def find(self, table, key):
        if isinstance(key, int) and key.bit_length() > 63:  # no row can have it
            return None
        column = KEYS.get(table, "id")
        row = self.conn.execute(
            f"SELECT * FROM {READ_AS.get(table, self._table(table))} "
            f"WHERE {column}=? AND workspace_id=?",
            (key, self.workspace_id)).fetchone()
        return dict(row) if row else None

    def get(self, table, key):
        row = self.find(table, key)
        if row is None:
            abort(404)
        return row

    def insert(self, table, values):
        values = {**values, "workspace_id": self.workspace_id}
        names = ",".join(values)
        marks = ",".join("?" * len(values))
        return self.conn.execute(
            f"INSERT INTO {self._table(table)}({names}) VALUES ({marks})",
            tuple(values.values())).lastrowid

    def update(self, table, key, values, where="", params=()):
        """Returns the number of rows changed. With an extra `where`, zero is an answer."""
        column = KEYS.get(table, "id")
        sets = ",".join(f"{name}=?" for name in values)
        count = self.conn.execute(
            f"UPDATE {self._table(table)} SET {sets} WHERE {column}=? AND workspace_id=? {where}",
            (*values.values(), key, self.workspace_id, *params)).rowcount
        if not count and not where:
            abort(404)
        return count

    def delete(self, table, key):
        column = KEYS.get(table, "id")
        count = self.conn.execute(
            f"DELETE FROM {self._table(table)} WHERE {column}=? AND workspace_id=?",
            (key, self.workspace_id)).rowcount
        if not count:
            abort(404)

    def query(self, sql, params=None):
        if ":wid" not in sql:
            raise ValueError("query must be scoped with :wid")
        bound = {**(params or {}), "wid": self.workspace_id}
        return [dict(row) for row in self.conn.execute(sql, bound)]

    def each(self, sql, params=None):
        """Like query, one row at a time."""
        if ":wid" not in sql:
            raise ValueError("query must be scoped with :wid")
        for row in self.conn.execute(sql, {**(params or {}), "wid": self.workspace_id}):
            yield dict(row)

    def one(self, sql, params=None):
        rows = self.query(sql, params)
        return rows[0] if rows else None

    # AI pastes. Two of their limits are for the whole service, so they are counted here.
    def reserve_paste(self, values, *, day, month, daily, monthly, running_since):
        """Take one place and count it: (paste id, None), or (None, which limit is full). Call
        inside the write transaction, which is what makes the last place go only once."""
        running = self.conn.execute(
            "SELECT COUNT(*) FROM ai_pastes WHERE status='running' AND started_at > ?",
            (running_since,)).fetchone()[0]
        if running >= 2:
            return None, "busy"
        used = self.conn.execute("SELECT pastes FROM ai_workspace_days WHERE workspace_id=? AND day=?",
                                 (self.workspace_id, day)).fetchone()
        if used and used[0] >= daily:
            return None, "daily"
        used = self.conn.execute("SELECT pastes FROM ai_months WHERE month=?", (month,)).fetchone()
        if used and used[0] >= monthly:
            return None, "monthly"
        paste_id = self.insert("ai_pastes", values)
        self.conn.execute(
            "INSERT INTO ai_workspace_days(workspace_id, day, pastes) VALUES (?,?,1) "
            "ON CONFLICT(workspace_id, day) DO UPDATE SET pastes = pastes + 1",
            (self.workspace_id, day))
        self.conn.execute("INSERT INTO ai_months(month, pastes) VALUES (?,1) "
                          "ON CONFLICT(month) DO UPDATE SET pastes = pastes + 1", (month,))
        return paste_id, None

    def delete_pastes(self):
        """Every paste of this workspace. Drafts stay and lose only their link to it."""
        self.conn.execute("DELETE FROM ai_pastes WHERE workspace_id=?", (self.workspace_id,))

    # The workspace row itself has no workspace_id column.
    def workspace(self):
        row = self.conn.execute("SELECT * FROM workspaces WHERE id=?", (self.workspace_id,)).fetchone()
        return dict(row) if row else None

    def update_workspace(self, values):
        sets = ",".join(f"{name}=?" for name in values)
        self.conn.execute(f"UPDATE workspaces SET {sets} WHERE id=?",
                          (*values.values(), self.workspace_id))

    def stamp_workspace(self, column, at):
        """Set one of the operator-count times, once."""
        if column not in ("first_sent_at", "first_approval_at", "first_billed_at", "week4_active_at"):
            raise ValueError("unknown stamp")
        self.conn.execute(f"UPDATE workspaces SET {column}=? WHERE id=? AND {column} IS NULL",
                          (at, self.workspace_id))

    def delete_workspace(self):
        """The only way a record goes: everything cascades from the workspace row."""
        self.conn.execute("DELETE FROM workspaces WHERE id=?", (self.workspace_id,))

    def checkpoint(self):
        self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
