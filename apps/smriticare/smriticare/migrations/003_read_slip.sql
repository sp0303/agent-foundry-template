BEGIN IMMEDIATE;
CREATE TABLE ai_consents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
  company TEXT NOT NULL, country TEXT NOT NULL, retention TEXT NOT NULL,
  version TEXT NOT NULL,                        -- of the notice wording, a constant in code
  given_by TEXT NOT NULL, given_at INTEGER NOT NULL,
  withdrawn_by TEXT, withdrawn_at INTEGER
);
CREATE UNIQUE INDEX ai_consent_active ON ai_consents(family_id) WHERE withdrawn_at IS NULL;
CREATE TABLE slip_reads (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family_id INTEGER NOT NULL,
  report_id INTEGER NOT NULL UNIQUE,
  status TEXT NOT NULL CHECK (status IN ('running','unconfirmed')),
  draft TEXT,                                   -- validated JSON
  started_at INTEGER NOT NULL,
  CHECK ((status = 'unconfirmed') = (draft IS NOT NULL)),
  FOREIGN KEY (report_id, family_id) REFERENCES reports(id, family_id) ON DELETE CASCADE
);
CREATE INDEX slip_reads_family ON slip_reads(family_id);
CREATE TABLE ai_family_days (
  family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
  day TEXT NOT NULL, reads INTEGER NOT NULL,
  PRIMARY KEY (family_id, day)
);
CREATE TABLE ai_months (month TEXT PRIMARY KEY, reads INTEGER NOT NULL);  -- service-wide
PRAGMA user_version = 3;
COMMIT;
