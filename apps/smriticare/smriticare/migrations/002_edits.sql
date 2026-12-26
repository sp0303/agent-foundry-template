-- SmritiCare schema, version 2: who last saved each shared record, so that a second
-- person's save can say who changed it (architecture.md 5.8).
BEGIN IMMEDIATE;
CREATE TABLE edits (
  family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,                           -- table name
  row_id INTEGER NOT NULL,
  by_name TEXT NOT NULL,                        -- display name at the time
  at INTEGER NOT NULL,
  PRIMARY KEY (family_id, kind, row_id)
);
PRAGMA user_version = 2;
COMMIT;
