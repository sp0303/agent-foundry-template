-- Stage 2: drafting extras from a client's pasted message (docs/task-ai.md).
BEGIN;
CREATE TABLE ai_consents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  company TEXT NOT NULL,
  version TEXT NOT NULL,                        -- hash of the notice wording and its three facts
  given_at INTEGER NOT NULL, withdrawn_at INTEGER
);
CREATE UNIQUE INDEX ai_consent_active ON ai_consents(workspace_id) WHERE withdrawn_at IS NULL;
CREATE TABLE ai_pastes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  workspace_id INTEGER NOT NULL,
  project_id INTEGER NOT NULL,
  form_key TEXT NOT NULL,
  text TEXT,                                    -- NULL once deleted
  status TEXT NOT NULL CHECK (status IN ('running','ready','failed')),
  problem TEXT,                                 -- why it failed
  more INTEGER NOT NULL DEFAULT 0,              -- "There may be more in their message."
  started_at INTEGER NOT NULL,
  UNIQUE (workspace_id, form_key),
  FOREIGN KEY (project_id, workspace_id) REFERENCES projects(id, workspace_id) ON DELETE CASCADE
);
CREATE INDEX ai_pastes_project ON ai_pastes(project_id);
CREATE TABLE ai_drafts (                        -- what AI added to an ordinary draft item
  item_id INTEGER PRIMARY KEY,
  workspace_id INTEGER NOT NULL,
  paste_id INTEGER REFERENCES ai_pastes(id) ON DELETE SET NULL,
  verdict TEXT NOT NULL CHECK (verdict IN ('extra','included','not_sure')),
  scope_line TEXT,                              -- the project's own line
  scope_list TEXT CHECK (scope_list IN ('included','not_included')),
  message TEXT,                                 -- covering message
  amount_removed INTEGER NOT NULL DEFAULT 0,
  made_up INTEGER NOT NULL DEFAULT 0,           -- from the fake provider
  checked_at INTEGER,                           -- NULL: no person has saved it yet
  CHECK ((verdict = 'not_sure') = (scope_line IS NULL)),
  CHECK ((scope_line IS NULL) = (scope_list IS NULL)),
  FOREIGN KEY (item_id, workspace_id) REFERENCES items(id, workspace_id) ON DELETE CASCADE
);
CREATE INDEX ai_drafts_paste ON ai_drafts(paste_id);
CREATE TABLE ai_workspace_days (
  workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  day TEXT NOT NULL, pastes INTEGER NOT NULL,   -- Indian date
  PRIMARY KEY (workspace_id, day)
);
CREATE TABLE ai_months (month TEXT PRIMARY KEY, pastes INTEGER NOT NULL);  -- service-wide
PRAGMA user_version = 3;
COMMIT;
