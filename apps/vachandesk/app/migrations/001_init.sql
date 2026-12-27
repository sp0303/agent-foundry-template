BEGIN;
CREATE TABLE workspaces (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  login_name TEXT NOT NULL UNIQUE,              -- stored lower case
  password_hash TEXT NOT NULL,
  recovery_hash TEXT NOT NULL,
  business_name TEXT,                           -- NULL until business details are saved
  phone TEXT, gstin TEXT,
  gst_mode TEXT NOT NULL DEFAULT 'excluding' CHECK (gst_mode IN ('excluding','including')),
  plan TEXT NOT NULL DEFAULT 'free',
  channel TEXT NOT NULL DEFAULT 'none',         -- label of the sign-up code used
  first_sent_at INTEGER,                        -- these four are set once, for operator counts
  first_approval_at INTEGER,
  first_billed_at INTEGER,
  week4_active_at INTEGER,
  created_at INTEGER NOT NULL
);
CREATE TABLE sessions (
  token_hash TEXT PRIMARY KEY,                  -- sha256 hex of the cookie value
  workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  csrf_token TEXT NOT NULL,
  flash TEXT,                                   -- one pending message key
  created_at INTEGER NOT NULL,
  last_seen_at INTEGER NOT NULL
);
CREATE INDEX sessions_workspace ON sessions(workspace_id);
CREATE TABLE devices (                          -- browsers that have signed in: their own login limit
  token_hash TEXT PRIMARY KEY,
  workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  created_at INTEGER NOT NULL
);
CREATE INDEX devices_workspace ON devices(workspace_id);
CREATE TABLE attempts (key TEXT NOT NULL, at INTEGER NOT NULL);
CREATE INDEX attempts_key ON attempts(key, at);

CREATE TABLE clients (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  contact TEXT NOT NULL,
  phone TEXT,                                   -- digits with country code, no plus
  email TEXT,
  created_at INTEGER NOT NULL,
  UNIQUE (id, workspace_id)
);
CREATE INDEX clients_workspace ON clients(workspace_id);
CREATE TABLE projects (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  workspace_id INTEGER NOT NULL,
  client_id INTEGER NOT NULL,
  title TEXT NOT NULL,
  included TEXT, not_included TEXT,
  agreed_paise INTEGER NOT NULL CHECK (agreed_paise >= 0),
  gst_mode TEXT NOT NULL CHECK (gst_mode IN ('excluding','including')),
  delivery_date TEXT,
  created_at INTEGER NOT NULL,
  UNIQUE (id, workspace_id),
  FOREIGN KEY (client_id, workspace_id) REFERENCES clients(id, workspace_id) ON DELETE CASCADE
);
CREATE INDEX projects_client ON projects(client_id);
CREATE INDEX projects_workspace ON projects(workspace_id);

CREATE TABLE items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  workspace_id INTEGER NOT NULL,
  project_id INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('scope','extra','noted')),
  status TEXT NOT NULL CHECK (status IN
    ('draft','sent','approved','declined','withdrawn','noted','removed')),   -- "expired" is worked out
  version INTEGER NOT NULL DEFAULT 1,
  replaces_id INTEGER,                          -- the version before this one
  confirms_id INTEGER,                          -- the noted item this asks about; copied to later versions
  form_key TEXT,                                -- random value from the form; stops double submits
  title TEXT NOT NULL,
  details TEXT,
  included TEXT, not_included TEXT, delivery_date TEXT,                      -- scope only
  price_paise INTEGER CHECK (price_paise >= 0),                              -- charged; NULL only in a draft
  no_charge INTEGER NOT NULL DEFAULT 0 CHECK (no_charge IN (0,1)),
  value_paise INTEGER NOT NULL DEFAULT 0 CHECK (value_paise >= 0),           -- normal value if no charge
  extra_days INTEGER NOT NULL DEFAULT 0 CHECK (extra_days BETWEEN 0 AND 365),
  gst_mode TEXT NOT NULL CHECK (gst_mode IN ('excluding','including')),
  valid_until TEXT,
  agreed_on TEXT, note TEXT,                    -- noted only
  link_nonce TEXT, link_hash TEXT UNIQUE,       -- 5.5
  created_at INTEGER NOT NULL,
  sent_at INTEGER,
  expires_at INTEGER,                           -- first second of the day after valid_until, Indian time
  closed_at INTEGER,
  decline_reason TEXT,
  nudged_at INTEGER,
  link_dropped_at INTEGER,                      -- the owner deleted the replacement for a cut link
  UNIQUE (id, workspace_id),
  UNIQUE (workspace_id, form_key),
  CHECK ((kind = 'noted') = (status IN ('noted','removed'))),
  CHECK ((kind = 'noted') = (agreed_on IS NOT NULL)),
  CHECK (status = 'draft' OR price_paise IS NOT NULL),
  CHECK (status = 'draft' OR kind = 'scope' OR no_charge = 1 OR price_paise > 0),
  CHECK (no_charge = 0 OR (price_paise IS 0 AND kind = 'extra')),
  CHECK (no_charge = 1 OR value_paise = 0),
  CHECK (status IN ('draft','noted','removed') OR
         (sent_at IS NOT NULL AND expires_at IS NOT NULL AND valid_until IS NOT NULL
          AND link_nonce IS NOT NULL AND link_hash IS NOT NULL)),
  CHECK ((status IN ('approved','declined','withdrawn','removed')) = (closed_at IS NOT NULL)),
  FOREIGN KEY (project_id, workspace_id) REFERENCES projects(id, workspace_id) ON DELETE CASCADE,
  FOREIGN KEY (replaces_id, workspace_id) REFERENCES items(id, workspace_id),
  FOREIGN KEY (confirms_id, workspace_id) REFERENCES items(id, workspace_id)
);
CREATE INDEX items_project ON items(project_id, status);
CREATE INDEX items_workspace ON items(workspace_id, status);
CREATE INDEX items_confirms ON items(confirms_id);
CREATE UNIQUE INDEX one_successor ON items(replaces_id) WHERE replaces_id IS NOT NULL;
CREATE UNIQUE INDEX one_confirmation ON items(confirms_id)
  WHERE confirms_id IS NOT NULL AND replaces_id IS NULL;
CREATE UNIQUE INDEX one_scope ON items(project_id)
  WHERE kind = 'scope' AND status IN ('sent','approved');

CREATE TABLE approvals (                        -- the record: written once, never changed
  item_id INTEGER PRIMARY KEY,
  workspace_id INTEGER NOT NULL,
  approver_name TEXT NOT NULL,
  approved_at INTEGER NOT NULL,
  shown_json TEXT NOT NULL,                     -- exactly what was on the page, 5.3
  FOREIGN KEY (item_id, workspace_id) REFERENCES items(id, workspace_id) ON DELETE CASCADE
);
CREATE INDEX approvals_workspace ON approvals(workspace_id);
CREATE TABLE questions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  workspace_id INTEGER NOT NULL,
  item_id INTEGER NOT NULL,
  text TEXT NOT NULL,
  asked_at INTEGER NOT NULL,
  reply TEXT, replied_at INTEGER,
  CHECK ((reply IS NULL) = (replied_at IS NULL)),
  FOREIGN KEY (item_id, workspace_id) REFERENCES items(id, workspace_id) ON DELETE CASCADE
);
CREATE INDEX questions_item ON questions(item_id);
CREATE INDEX questions_workspace ON questions(workspace_id, replied_at);
CREATE TABLE billings (                         -- separate, so undoing it never touches the record
  id INTEGER PRIMARY KEY AUTOINCREMENT,         -- never reused: an undo names exactly one
  item_id INTEGER NOT NULL UNIQUE,
  workspace_id INTEGER NOT NULL,
  billed_at INTEGER NOT NULL,
  FOREIGN KEY (item_id, workspace_id) REFERENCES items(id, workspace_id) ON DELETE CASCADE
);
CREATE INDEX billings_workspace ON billings(workspace_id);

CREATE TABLE fresh_links (                      -- a new link to the same item; the newest one is current
  link_hash TEXT PRIMARY KEY,
  link_nonce TEXT NOT NULL,
  item_id INTEGER NOT NULL,
  workspace_id INTEGER NOT NULL,
  created_at INTEGER NOT NULL,
  FOREIGN KEY (item_id, workspace_id) REFERENCES items(id, workspace_id) ON DELETE CASCADE
);
CREATE INDEX fresh_links_item ON fresh_links(item_id);
CREATE INDEX fresh_links_workspace ON fresh_links(workspace_id);
CREATE TABLE dead_links (                       -- links cut off for good
  link_hash TEXT PRIMARY KEY,
  item_id INTEGER NOT NULL,
  workspace_id INTEGER NOT NULL,
  reason TEXT NOT NULL CHECK (reason IN ('wrong_person','restore')),
  cut_at INTEGER NOT NULL,
  FOREIGN KEY (item_id, workspace_id) REFERENCES items(id, workspace_id) ON DELETE CASCADE
);
CREATE INDEX dead_links_item ON dead_links(item_id);
CREATE INDEX dead_links_workspace ON dead_links(workspace_id);

-- Guards. App code checks first and answers politely; these stop bugs.
CREATE TRIGGER items_start BEFORE INSERT ON items
WHEN NEW.status NOT IN ('draft','noted')
BEGIN SELECT RAISE(ABORT, 'item must start as draft or noted'); END;

CREATE TRIGGER items_frozen BEFORE UPDATE OF
  id, workspace_id, project_id, kind, version, replaces_id, confirms_id, form_key, title, details, included,
  not_included, delivery_date, price_paise, no_charge, value_paise, extra_days, gst_mode, valid_until,
  agreed_on, note, link_nonce, link_hash, created_at, sent_at, expires_at ON items
WHEN OLD.status <> 'draft'
BEGIN SELECT RAISE(ABORT, 'item is frozen'); END;

CREATE TRIGGER items_moves BEFORE UPDATE OF status ON items
WHEN NOT (
  (OLD.status = 'draft' AND NEW.status = 'sent')
  OR (OLD.status = 'sent' AND NEW.status = 'approved'
      AND EXISTS (SELECT 1 FROM approvals WHERE item_id = OLD.id))
  OR (OLD.status = 'sent' AND NEW.status IN ('declined','withdrawn')
      AND NOT EXISTS (SELECT 1 FROM approvals WHERE item_id = OLD.id))
  OR (OLD.status = 'noted' AND NEW.status = 'removed'))
BEGIN SELECT RAISE(ABORT, 'move not allowed'); END;

CREATE TRIGGER items_closed BEFORE UPDATE OF closed_at, decline_reason ON items
WHEN OLD.status NOT IN ('sent','noted')
BEGIN SELECT RAISE(ABORT, 'item is closed'); END;

CREATE TRIGGER items_keep BEFORE DELETE ON items
WHEN OLD.status <> 'draft' AND EXISTS (SELECT 1 FROM workspaces WHERE id = OLD.workspace_id)
BEGIN SELECT RAISE(ABORT, 'only drafts can be deleted'); END;

CREATE TRIGGER approvals_open BEFORE INSERT ON approvals
WHEN NOT EXISTS (SELECT 1 FROM items WHERE id = NEW.item_id AND workspace_id = NEW.workspace_id
                 AND status = 'sent' AND NEW.approved_at < expires_at)
BEGIN SELECT RAISE(ABORT, 'item is not open'); END;

CREATE TRIGGER approvals_dead BEFORE INSERT ON approvals
WHEN EXISTS (SELECT 1 FROM dead_links WHERE link_hash = COALESCE(
  (SELECT link_hash FROM fresh_links WHERE item_id = NEW.item_id ORDER BY rowid DESC LIMIT 1),
  (SELECT link_hash FROM items WHERE id = NEW.item_id)))
BEGIN SELECT RAISE(ABORT, 'link was cut off'); END;

CREATE TRIGGER dead_links_no_replace BEFORE INSERT ON dead_links
WHEN EXISTS (SELECT 1 FROM dead_links WHERE link_hash = NEW.link_hash)
BEGIN SELECT RAISE(ABORT, 'link stays cut'); END;

CREATE TRIGGER dead_links_fixed BEFORE UPDATE ON dead_links
BEGIN SELECT RAISE(ABORT, 'link stays cut'); END;

CREATE TRIGGER dead_links_keep BEFORE DELETE ON dead_links
WHEN EXISTS (SELECT 1 FROM workspaces WHERE id = OLD.workspace_id)
BEGIN SELECT RAISE(ABORT, 'link stays cut'); END;

CREATE TRIGGER approvals_fixed BEFORE UPDATE ON approvals
BEGIN SELECT RAISE(ABORT, 'approval cannot change'); END;

CREATE TRIGGER approvals_keep BEFORE DELETE ON approvals
WHEN EXISTS (SELECT 1 FROM workspaces WHERE id = OLD.workspace_id)
BEGIN SELECT RAISE(ABORT, 'approval cannot be deleted'); END;

CREATE TRIGGER questions_fixed BEFORE UPDATE ON questions
WHEN OLD.reply IS NOT NULL OR NEW.id <> OLD.id OR NEW.text <> OLD.text OR NEW.asked_at <> OLD.asked_at
  OR NEW.item_id <> OLD.item_id OR NEW.workspace_id <> OLD.workspace_id
BEGIN SELECT RAISE(ABORT, 'thread cannot change'); END;

CREATE TRIGGER questions_keep BEFORE DELETE ON questions
WHEN EXISTS (SELECT 1 FROM workspaces WHERE id = OLD.workspace_id)
BEGIN SELECT RAISE(ABORT, 'thread cannot be deleted'); END;

-- A replace deletes the old row without asking the delete guards, and "UPDATE OF id" does not see
-- a write to rowid. So both are refused here, on every insert and update.
CREATE TRIGGER workspaces_no_replace BEFORE INSERT ON workspaces
WHEN EXISTS (SELECT 1 FROM workspaces WHERE id = NEW.id)
  OR EXISTS (SELECT 1 FROM workspaces WHERE login_name = NEW.login_name)
BEGIN SELECT RAISE(ABORT, 'workspace exists'); END;

CREATE TRIGGER workspaces_keep_id BEFORE UPDATE ON workspaces
WHEN NEW.id <> OLD.id
  OR EXISTS (SELECT 1 FROM workspaces WHERE login_name = NEW.login_name AND id <> OLD.id)
BEGIN SELECT RAISE(ABORT, 'workspace cannot be replaced or renumbered'); END;

CREATE TRIGGER items_no_replace BEFORE INSERT ON items
WHEN EXISTS (SELECT 1 FROM items WHERE id = NEW.id)
  OR EXISTS (SELECT 1 FROM items WHERE workspace_id = NEW.workspace_id AND form_key = NEW.form_key)
  OR EXISTS (SELECT 1 FROM items WHERE link_hash = NEW.link_hash)
  OR EXISTS (SELECT 1 FROM items WHERE replaces_id = NEW.replaces_id)
  OR EXISTS (SELECT 1 FROM items WHERE confirms_id = NEW.confirms_id
             AND replaces_id IS NULL AND NEW.replaces_id IS NULL)
BEGIN SELECT RAISE(ABORT, 'item exists'); END;

CREATE TRIGGER items_keep_id BEFORE UPDATE ON items
WHEN NEW.id <> OLD.id
  OR EXISTS (SELECT 1 FROM items WHERE workspace_id = NEW.workspace_id AND form_key = NEW.form_key
             AND id <> OLD.id)
  OR EXISTS (SELECT 1 FROM items WHERE link_hash = NEW.link_hash AND id <> OLD.id)
  OR EXISTS (SELECT 1 FROM items WHERE replaces_id = NEW.replaces_id AND id <> OLD.id)
  OR EXISTS (SELECT 1 FROM items WHERE confirms_id = NEW.confirms_id AND id <> OLD.id
             AND replaces_id IS NULL AND NEW.replaces_id IS NULL)
  OR (NEW.kind = 'scope' AND NEW.status IN ('sent','approved')
      AND EXISTS (SELECT 1 FROM items WHERE project_id = NEW.project_id AND id <> OLD.id
                  AND kind = 'scope' AND status IN ('sent','approved')))
BEGIN SELECT RAISE(ABORT, 'item cannot be replaced or renumbered'); END;

CREATE TRIGGER questions_no_replace BEFORE INSERT ON questions
WHEN EXISTS (SELECT 1 FROM questions WHERE id = NEW.id)
BEGIN SELECT RAISE(ABORT, 'thread cannot change'); END;

CREATE TRIGGER projects_locked BEFORE UPDATE OF
  agreed_paise, included, not_included, delivery_date, gst_mode ON projects
WHEN EXISTS (SELECT 1 FROM items WHERE project_id = OLD.id AND status = 'approved')
BEGIN SELECT RAISE(ABORT, 'project is locked'); END;
PRAGMA user_version = 1;
COMMIT;
