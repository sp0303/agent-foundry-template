# VachanDesk: architecture

Covers PRD "Must have" 1-13 and K1-K15 ([prd.md](prd.md)). Look, order on the page and wording come from `../design/spec.md`.
This file wins on routes, data and behaviour.

## 1. Boundary

**In:** PRD items 1-13, plus what makes them safe to run: changing the password, a new recovery code, a privacy page, removing a
noted extra entered by mistake, operator commands.

**Out:** the PRD's "Not in this version" list, plus deleting a single client or project, more than one login per workspace, email or
push alerts, recording that a link was opened, storing the client's IP address, a second language (only prepared for).

## 2. Components

```
owner's browser ---+
                   +--HTTPS--> reverse proxy (TLS) --HTTP--> gunicorn (2 workers x 4 threads, gthread)
client's browser --+                                           Flask package "app"
 (/c/<token>)                                                    before_request: session or link, CSRF
                                                                 route modules -> store.py -> in-memory SQLite <-> MongoDB
operator / cron --> flask --app app init | backup | restore | after-restore | reset-owner | report
```

One host, one `DATA_DIR` (`link.key`, export locks, `backups/`), and one MongoDB server (`MONGO_URL`, `MONGO_DB`).
The server makes no outside calls except MongoDB: it builds WhatsApp and email links that the owner's own device opens.

**Name:** `app/brand.py` holds `NAME = "VachanDesk"`, the only place it appears in code; text uses `{app}`. The package, cookies and data
files have neutral names, so a rename is one line plus the docs and the folder.

## 3. Data

Instants are INTEGER UTC epoch seconds (`*_at`); calendar dates are `YYYY-MM-DD` text in Indian time; money is INTEGER paise
(`*_paise`). No floats.

The starting **scope**, an **extra**, and an extra **noted** as agreed elsewhere share one table, `items`. Each version is its own row.

```sql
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
```

**Deleting a workspace** is the only way a record goes. SQLite removes the parent row before it cascades, so the `*_keep` triggers then find
no workspace and let the rows go.

**Limit of the promise:** no request can change a record, but someone with the database file can drop a trigger. The privacy page says
"cannot be edited in the app", never "tamper-proof".

**Connection and storage (MongoDB + in-memory SQLite):** MongoDB is a single server (no transactions). One document per workspace in
`workspaces` holds `{_id, rev, schema, login_name, tables, seq, lease}` with all rows of that workspace except `sessions`, `devices` and
`attempts` (stored in rowid order, preserving `fresh_links` order). `seq` holds `sqlite_sequence` (new workspaces start `clients`,
`projects`, `items`, `questions`, `billings` at `id * 1_000_000`). Indexes: unique `login_name`, `tables.items.link_hash`,
`tables.fresh_links.link_hash`. `sessions` (`_id` = token hash, index `workspace_id`), `devices` (`_id` = token hash, index `workspace_id`),
`throttle` (`{_id: key, hits: [{id, at}], last}`), and `meta` (`schema` version and `workspace_id` counter) live directly in MongoDB.

Each request loads the workspace document into an in-memory SQLite connection (`isolation_level=None`, `sqlite3.Row`, `foreign_keys=ON`,
`recursive_triggers=ON`, `PRAGMA query_only=ON` outside `tx`). Refilling uses `conn.deserialize()` of a cached trigger-free template,
inserts rows with foreign keys off, restores `sqlite_sequence`, turns foreign keys and recursive triggers on, runs `PRAGMA foreign_key_check`,
and creates the triggers. Inside `tx()`, a 15-second lease is taken with `find_one_and_update` using MongoDB's clock (`$$NOW`), retrying every
25 ms for 5 seconds (`Busy` on timeout, `Missing` if absent). If the body changed rows, the document is saved atomically with `replace_one`
matching `_id`, `rev`, and `lease.token`, incrementing `rev` and removing `lease`, before `COMMIT` in memory. Deleting a workspace deletes
its sessions and devices first, then the document. `003_mongo.sql` drops `sessions`, `devices`, and `attempts` (`user_version = 3`).

`mongo()` creates one `MongoClient` per process and URL (after gunicorn forks) with `serverSelectionTimeoutMS=5000`, `w=1`, `journal=True`.
Throttle updates each key with one atomic pipeline update (dropping expired hits and appending only when under the limit); if a later key is
full, earlier additions are pulled before returning 429. Session/device deletion for password or code changes runs inside `tx(workspace_id)`
before saving the workspace document. Hash passwords before opening `tx()`.

**Input limits** (trim; strip control characters, except newlines in long text; blank becomes NULL):

| Fields | Limit |
|---|---|
| Names, titles, contact | 120 characters |
| Approver's name | 1-80, with at least one letter in any script |
| Details, included, not included | 3,000 |
| Question, reply | 1,000 |
| Decline reason, note on a noted extra | 500 |
| Money | `[0-9]` with optional `₹`, spaces, commas and up to 2 decimals; at most ₹99,99,99,999.99. A third decimal is an error, not rounded |
| Price of an extra | Above zero. May be blank only when saving a draft; sending then answers 400 "Enter a price" |
| Valid until | today to today + 365 |
| Agreed on (noted) | not in the future |
| Phone | 10 digits starting 6-9, with optional `0` or `+91`, stored as `91…`; or `+` and 8-15 digits. May be blank for a client |
| Email | one `@`, no spaces, none of `? & , ;`, 200 characters |
| GSTIN | 15 letters and digits, upper-cased; not verified |
| Request body | 256 KiB, else 413 |

**`002_set_asides.sql`** (K16). `set_asides` (item, workspace, reason, when) marks an answer the owner says was not their client's. It is
insert-only, needs an approved or declined item whose current link is already cut, and stops fresh links for that item. The item and approval
rows are never touched. The view `items_now` is what the app reads: there a marked item has status `set_aside`, with `answer` holding what it
was, so code asking for `approved` or `declined` leaves it out by itself. Writes still go to `items`; raw reads stay only in `cli.py` and
`links.py`, held by a source-scan test. The `one_scope` index is dropped, because an index cannot look at `set_asides`: the trigger
`items_keep_id` alone now allows one live scope, and `projects_locked` ignores set-aside yeses.

## 4. Routes

Paths sit under the optional URL prefix. "Owner" = logged in; every id is looked up inside that workspace. POST success answers 303 unless
noted. Common errors, not repeated: logged out → 303 to `/login?next=…` for **every** non-public path, known or not; business details not yet
saved → 303 to `/setup`; bad CSRF → 400; invalid fields → 400 with the form refilled; unknown or another workspace's id → 404.

| Method | Path | Who | Purpose | Specific errors |
|---|---|---|---|---|
| GET | `/healthz` | public | 200 `{"status":"ok"}` after MongoDB ping, matching schema version, and a writable `DATA_DIR` | 503 |
| GET | `/static/...` | public | CSS, JS | |
| GET | `/welcome` | public | Landing. `/` when logged out goes here | |
| GET | `/privacy` | public | What is stored, what remains after deletion, operator contact | |
| GET, POST | `/signup` | public | Create workspace; `?code=` prefills. POST shows the recovery code once (200) | 400 bad code or name taken; 429 |
| GET, POST | `/login` | public | Sign in | 400, same message for unknown name and wrong password; 429 |
| GET, POST | `/recover` | public | Login name, recovery code, new password; shows a new code once (200) | 400 generic; 429 |
| GET | `/goodbye` | public | After workspace deletion | |
| GET | `/c/<token>` | link holder | Client page in any state (5.2). Writes nothing | 404; 410 cut off or set aside (POSTs too) |
| POST | `/c/<token>/approve` | link holder | `name`, `shown` (5.4) | 400 name; 403 sender; 409 not open, or figures changed |
| POST | `/c/<token>/decline` | link holder | `reason` optional | 403; 409 not open |
| POST | `/c/<token>/question` | link holder | `text` | 400; 403; 409 not open; 429 |
| POST | `/logout` | owner | End this session | |
| GET, POST | `/setup` | owner | Business details after sign-up | |
| GET | `/` | owner | Home (5.7) | |
| GET | `/unbilled.csv` | owner | Unbilled list (5.7) | |
| GET | `/clients` | owner | List | |
| GET, POST | `/clients/new`, `/clients/<id>/edit` | owner | Client form | |
| GET | `/clients/<id>` | owner | Client and projects | |
| GET, POST | `/clients/<id>/projects/new` | owner | Project form | 409 plan limit |
| GET | `/projects/<id>` | owner | Tally, extras, scope, timeline | |
| GET, POST | `/projects/<id>/edit` | owner | Title always; the rest until locked (5.2) | 409 locked field sent |
| POST | `/projects/<id>/scope` | owner | Send the starting scope; goes to its send sheet | 409 already confirmed |
| GET | `/projects/<id>/statement` | owner | Printable statement | |
| GET, POST | `/extras/new` | owner | Fast path; `?project=` preselects; may create client and project in the same transaction. `do=send` or `do=draft` | 409 plan limit |
| GET, POST | `/extras/noted/new` | owner | Record one agreed elsewhere | 409 plan limit |
| GET | `/items/<id>` | owner | Extra or scope page | |
| GET, POST | `/items/<id>/edit` | owner | Edit a draft | 409 not a draft |
| POST | `/items/<id>/send` | owner | Draft → sent | 400 price missing or date passed; 409 not a draft |
| GET | `/items/<id>/share` | owner | Send sheet; `?m=nudge` or `?m=answered` picks the message | 409 never sent |
| POST | `/items/<id>/withdraw` | owner | Open → withdrawn | 409 not open |
| POST | `/items/<id>/wrong-person` | owner | Cut off every link sent so far; a fresh link for the same version, up to 20 | 409 never sent, or the newest sent version is set aside |
| POST | `/items/<id>/set-aside` | owner | `reason`. Stop counting an answer; cut every link (5.5). Pressed twice: nothing changes | 400 no reason; 409 not answered |
| POST | `/items/<id>/send-again` | owner | New version of a set-aside extra, sent, valid 7 days; its send sheet. Twice: the version already open | 409 not set aside, a newer version, note removed, or a limit |
| POST | `/items/<id>/revise` | owner | New draft version; withdraws an open one in the same step | 409 approved, noted, scope, already replaced, or a limit |
| POST | `/items/<id>/delete` | owner | Delete a draft | 409 not a draft |
| POST | `/items/<id>/confirm` | owner | Draft asking the client to confirm a noted extra | 409 not noted, or asked already |
| POST | `/items/<id>/remove` | owner | Take back a noted extra | 409 billed, or answered by the client (a billed note the client refused can be removed) |
| POST | `/items/<id>/billed`, `/unbilled` | owner | Mark or undo; both idempotent | 409 not counted, or no charge |
| POST | `/items/<id>/nudged` | owner | Sets `nudged_at`; 204 | 409 not open |
| POST | `/questions/<id>/reply` | owner | One reply per question; goes to the send sheet | 409 replied, or item not open |
| GET, POST | `/settings` | owner | Business details, plan use | |
| GET, POST | `/settings/password` | owner | Current and new password; ends other sessions | 400; 429 |
| POST | `/settings/recovery-code` | owner | Password; shows a new code once (200) | 400; 429 |
| GET | `/settings/export` | owner | ZIP, streamed | 429 one already running |
| GET, POST | `/settings/delete` | owner | Business name and password to confirm | 400; 429 |

## 5. Algorithms

### 5.1 Which extras count, totals and dates

Pure functions in `tally.py`, used by every page, statement and CSV. An item **counts** when it is an `extra` with status `approved`, or
`noted`, unless an item with that `confirms_id` is `approved` or `declined`: once the client answers, the answer replaces the note. While the
question is open, expired or withdrawn, the note still counts.

A **set-aside** item counts nowhere: not in a total, goodwill, delivery date, unbilled list or client figure, and a note it was asked about
counts again. If it had been billed, the billing stays: Home, project, item page and CSV ("Answer set aside", 0.00) say "You billed ₹X for
this, and that answer was set aside" until it is undone, and every later version's page says not to bill it twice. If its note was billed
first, ₹X is only what was billed on top of the note.

**Never billed twice.** A billing reaches up to its item's price. While a set-aside confirmation is billed, its note counts in the total but is
not offered for billing, and marking it billed is refused. A later yes on the same work offers only the part of its price beyond what the
note or a set-aside answer was billed for. `tally.py` holds both rules; a randomised test checks them against a plain model. Billings on the
same piece of work are undone newest first: undoing an earlier one while a later one still stands is refused (409, nothing changes) and names
the later billing, and pages offer undo only for the newest standing billing. Once a later yes stands on the same work, it settles the
set-aside warning on Home, the project page, the later version and the CSV: equal or higher drops the warning and notes how much is already
billed, while a lower price shows "You billed ₹X more than agreed". The set-aside item's own page keeps the fact either way.

```
total      = agreed_paise + sum(price_paise of counted)
goodwill   = sum(value_paise of counted with no_charge)
delivery   = delivery_date + sum(extra_days of counted) calendar days     (None if no delivery_date)
unbilled   = sum(price_paise of counted that is not billed, less what was already billed on its note)
```

**Billing a note that is later confirmed.** A note marked billed keeps its `billings` row. If the client's answer is for no more than the
note's price, the confirmation counts as billed (`items.billed`; no second row). For a higher price only the difference is unbilled, with
"₹2,000 of this is already billed"; for a lower one nothing is owed and it says "You billed ₹X more than agreed". If the client says no to a
billed note, it leaves the total but the item, project, Home and CSV ("Client said no", amount 0.00) say "You billed ₹X for this, and the client
said no" until the billing is undone or the note removed. Home, the project, the item
page and the CSV (column "Billing note"; over-billed rows carry amount 0.00) show the same.
**Stale and double presses.** An "Undo billed" form names the one billing it takes back (`billings.id`, never reused); if that has gone, nothing
changes and it says so. A "Mark billed" form carries the amount it showed; if what is owed has changed since, nothing is marked. Undo is offered
wherever a billing message appears.

**Send these links again** (after a restore) drops an item once its new version is sent or its new draft deleted, or its note removed.

**Dates.** A year is printed when it is not the current one or the two dates shown differ in year; approved pages and statements always
print it. Project dates are from 2000-01-01 to about ten years ahead; arithmetic on stored dates clamps and never raises.

Weekends are not skipped. Money shows as `₹` plus Indian grouping (last three digits, then pairs); paise only when non-zero, then two digits.

### 5.2 States

```
draft --send--> sent --+--approve--> approved
  |                    +--decline--> declined
  +--delete            +--withdraw or revise--> withdrawn            noted --remove--> removed
```

Every move is one conditional update inside `tx()`: `WHERE id AND workspace_id AND status=<from>`, for moves from `sent` also `AND expires_at > :now`.
`now` is read once, **after** the write lock is held. Zero rows means someone else was first: reload and answer from the new state. If the
client said yes just before a withdraw or revise, the owner gets 409 "They've just said yes" and nothing changes.

`view_state(item, now)`, the first that fits:

```
set aside                              -> set_aside
approved                               -> approved
a later version has been sent          -> replaced
declined                               -> declined
withdrawn, a later version is a draft  -> updating
withdrawn                              -> withdrawn
sent and now < expires_at              -> open
sent                                   -> expired
```

`expires_at` is 00:00 Indian time on the day after `valid_until`, so 23:59:59 is still a yes (K4). "Replaced" links to the newest version
that has been sent, whatever its state.

- **Revise** copies the wording into a draft with `version + 1`, `replaces_id` and the same `confirms_id`. It counts towards the extras limit, and one extra or scope has at most `versions` versions (5.10).
- **Scope** has no draft step: sending copies the project's fields into a new item and sends it. An open one is reused; an expired one is
  withdrawn first; `replaces_id` is the project's previous scope item. To change it: withdraw, edit the project, send again.
- **Project lock:** price, scope text, delivery date and GST label are read-only once any item is approved, or while a scope link is open.
- **GST label:** copied from workspace to new project, then to each item. Changing the setting updates only projects with no item beyond draft.
- **Double submit:** new and noted forms carry a random `form_key`; if it already exists in the workspace, redirect to that item.

### 5.3 What the client sees, live or frozen

`build_offer(store, item) -> dict` is the only source for the client page. It holds:

- business name and phone, project title, kind, version, title, details (or included / not included), price, no-charge and value, extra days, GST label, valid until;
- for an extra: total so far, new total, delivery so far, new delivery, and the sum of noted extras inside the total so far;
- the question thread; the exact sentence under the button ("You're saying yes to ₹4,000 (excluding GST).");
- `set_aside`, only when an earlier version's answer was set aside: the answer, when it was given, price and no-charge, oldest first. Never the
  typed name or reason. Being part of the offer it is covered by `shown` and frozen into a later yes; pages without it keep their fingerprint.
- `v: 1`, the layout number. Later releases must still render old layouts.

| | Wording, price, days, GST label, valid until | Totals, delivery, thread, business and project name |
|---|---|---|
| Open | Frozen at sending | **Live**, so the client always decides on true figures |
| Approved | Frozen | **Frozen at the yes**, read from `shown_json`, labelled with the time |
| Declined, expired, withdrawn, replaced | Frozen | Names live; **no totals**, so old links do not follow the project |

"Total so far" leaves out the noted extra this item asks about, or it would count twice. If other noted extras are inside it, the page says
"Includes ₹2,000 noted by {business}, not confirmed by link." Otherwise a yes to one extra would look like a yes to the others.

### 5.4 Approve

The form carries `shown`: SHA-256 of the offer as canonical JSON (sorted keys, no spaces, UTF-8).

```
tx():
  now = clock.now(); item = by link hash, else 404
  approved -> 303 to the page ("Already confirmed"); any other state than open -> 409 with that state's page
  name empty -> 400
  offer = build_offer(store, item)
  sha256(canonical(offer)) != shown -> 409, same page with the new figures, name kept:
                                       "Something changed while you were reading. Check it and tap yes again."
  INSERT approvals(item, name, now, canonical(offer))
  UPDATE items SET status='approved', closed_at=now  (5.2; must change one row)
  set workspaces.first_approval_at if this is an extra and it is empty
-> 303 /c/<token>?done=1
```

So the stored record matches the page, though GET stores nothing. If two extras are open at once, the second yes always shows a total that
includes the first. `?done=1` only picks the heading "Done. It's confirmed.", and only if the item is approved.

A double tap finds `approved` and changes nothing; the first name stays. Decline works the same way without `shown`. Neither is throttled:
each can succeed once, and Indian mobile networks put many people behind one IP address.

**Questions:** at most 20 per item and 3 unanswered; a repeat of the last unanswered one is ignored. A reply changes the offer, so a client
with an old page sees it before the yes counts. Threads close with the item; Home lists only open items' questions.

### 5.5 Client links

`token = lower(base32(HMAC-SHA256(link_key, link_nonce)))[:26]`, 130 bits. The nonce is 16 random bytes made at sending; the row keeps the
nonce and `SHA-256(token)`. Requests are found by the hash. To show the link again, the server works the token out from the nonce and `DATA_DIR/link.key`.

Why: a plain hash cannot be copied again, a new token on each copy would kill the link the client has, and a plain token would let anyone with
a stolen backup say yes as the client. The cost is one key file, kept out of backups. If it is lost, links already sent keep working,
but cannot be shown again; the page then offers a new version. Always compare the derived hash with `link_hash` before showing a link.

**An old link follows on to the newest version** by design. When it reached the wrong person, **This link reached the wrong person** records
the hash of every link sent so far in `dead_links`
(insert-only) and gives the newest sent version a fresh link **in place** (`fresh_links`): no new version, nothing counted towards a limit, and
the version stays open, approved or declined, so the fresh link shows the same page. A dead link answers 410 with only "This link no longer
works. Ask the business for a new one": no title, price or name, for GET and every POST. A POST already on its way is checked again inside the
write transaction. It works for a scope too. One extra or scope has at most 20 fresh links, all versions together; after that a press still
cuts, makes no fresh link and withdraws an open version, so nothing waits on a dead link.

**Setting an answer aside** cuts every link sent for every version in the same transaction, and a newer sent version gets a fresh link in
place. A dead link cut at or before the set-aside, for that version or an earlier one, says more than other dead links: "An answer about this
was set aside on {date}. The business says it wasn't from its client. If it was you, please ask whoever sent you this link." Still no title,
price or name. A link never proved who said yes, so an owner could set aside a real client's yes: this leaves that visible (old links, the
next version's page, the statement, the kept record), not impossible.

Lower-case letters and digits only: WhatsApp would mangle `_`, `*` or a trailing `-`. Links use `PUBLIC_URL`, never the request's host.

**A link proves that someone holding it said yes, not who.** The owner has it too. If the request carries a session of the same workspace, the
page shows no buttons ("This is what your client sees") and POSTs answer 403. That stops accidents, not a determined cheat.

### 5.6 Messages

`messages.py` builds the texts of spec section 9 and picks by item: scope, no charge, new version or normal; `?m=` only for nudge and
answered. No-charge with value 0 drops the bracket. A set-aside extra sent again unchanged uses the normal message, not "I've updated".

- WhatsApp: `https://wa.me/<digits>?text=<…>`, without the digits if there is no phone. Email: `mailto:<address>?subject=<…>&body=<…>`, newlines as `%0D%0A`.
- Encode every value with `urllib.parse.quote(value, safe="")`; `quote_plus` would show plus signs.
- They are plain links with `target="_blank" rel="noopener noreferrer"`. A POST that redirects would be blocked by `form-action 'self'` in Chrome.
- **Nudge** is such a link, so it is one tap. JS also sends `navigator.sendBeacon` with the CSRF token to `/items/<id>/nudged`; without JS only the "Nudged today" label is missing.

### 5.7 Noted extras, Home, statement, CSV

**A noted extra can never look like a yes**, by construction: `kind='noted'` cannot be `approved` (CHECK), cannot have an approval row
(trigger), and has no link. Templates draw the PAKKA stamp and "Approved by" only from an `approvals` row. Its grey "Noted" badge always comes
with the words "Noted by you, not confirmed by the client". It has a price above zero, a date and a private note; a mistake is removed and entered again.

- **Home lists** (questions, said yes, billing notes, send again, waiting, closed) show 20 rows, then "Show all N", 100 to a page; every
  total and count covers all rows.
- **Home** follows the spec. When the headline includes noted money, its label becomes "agreed, not billed yet", with a second line
  "₹2,000 of this is noted by you, not confirmed by the client". "Recently closed" means 30 days and no later version.
- **Set aside:** Home's "Recently closed" keeps one with no later version for 30 days. The statement ends with "Answers set aside by
  {business}, not counted" (title, yes or no, amount, date answered, date set aside; no names or reasons) until a later version has a yes
  that stands; a later no does not remove it. The timeline keeps the answer and adds "Set aside".
- **Project page:** approved and noted extras are separate tally lines. The timeline is worked out from stored times, not an event table.
- **Statement:** approved rows come from `shown_json`. Noted rows follow in their own table, "Noted by {business}, not confirmed by link",
  without an "Approved by" column. Pages the client can see name the business; "you" is only used on the owner's screens. This replaces the spec's "Only approved extras appear" (K14).
- **CSV:** the items behind the headline figure: client, project, extra, amount (`4000.00`), GST label, days, confirmation (`Approved by client` or
  `Noted by you, not confirmed by the client`), approved by, date. UTF-8 with BOM, all cells quoted. If a text cell's first non-space
  character is `= + - @`, or it starts with tab or CR, prefix `'`. The export uses the same writer.

### 5.8 Workspace isolation

`WorkspaceStore(conn, workspace_id)` in `store.py` is created by `before_request` as `g.store`, from the session or, on `/c/`, from the item
found by link hash. `workspace_id` never comes from a URL or form.

- `get(table, id)`: `WHERE id=? AND workspace_id=?`, or 404. `insert` sets `workspace_id`; `update` and `delete` add it and give 404 on zero rows.
- `query(sql, params)` binds `:wid` and raises if `:wid` is not in the SQL.

Table and column names come from code constants. Raw connections only in `db.py`, `store.py`, `auth.py`, `links.py` and `cli.py`; a test scans for
exceptions. `/c/` templates get only the offer dict and the state, never a row.

### 5.9 Accounts (Google login only, `004_google.sql`)

- **Identity:** Google Identity Services ID token (popup mode), verified in `app/google.py` (`RS256` only, `PyJWKClient` cached with 5 s timeout, audience = `GOOGLE_CLIENT_ID`, issuer `https://accounts.google.com` or `accounts.google.com`, 60 s leeway, `email_verified` true, non-empty `sub`, matching one-time browser nonce). Accounts are keyed by `google_sub`, never by email; `email` and `owner_name` are refreshed on each sign-in.
- **Migration `004_google.sql` (user_version 4):** renames `login_name` to `google_sub`, drops `password_hash` and `recovery_hash`, adds `email` and `owner_name`. MongoDB top-level field becomes `google_sub` with a unique index; `migrate` drops the old `login_name` index.
- **Session:** 32 random bytes in the cookie, SHA-256 in MongoDB `sessions`, storing `workspace_id`, `email`, `csrf_token`, optional `acting`, `flash`, `created_at`, `last_seen_at`. Ends after 30 idle days or 90 in total; `last_seen_at` is written at most hourly. No `devices` collection.
- **Admin & blocking:** `is_admin()` checks the session email against `ADMIN_EMAILS` on every request. `act_as(owner_id)` / `stop_acting()` store or clear `acting` on the session and rotate its CSRF token. `blocked` collection (`{_id: email}`) prevents signing in or keeping a session.
- **Nonce:** generated per page load, kept hashed in an HttpOnly cookie (`ws_anon` on `/login`, `ws_nonce` on `/settings/delete`), recorded in `used_nonces` on consumption so each nonce works once.
- **Sign-up codes:** `SIGNUP_CODES` pairs reusable codes with channel labels, compared in constant time, ignoring case. With `OPEN_SIGNUP=0` a valid code is required for new workspaces (`ADMIN_EMAILS` and existing accounts never need one). With open sign-up an unknown code counts as `none`.
- **Removed:** passwords, recovery codes, `/recover`, `/settings/password`, `/settings/recovery-code`, `devices`, `reset-owner`. `/signup` redirects to `/login` keeping `?code=`. Deleting a workspace requires the business name and a fresh Google sign-in (`auth.fresh_google`).
- **Headers:** only pages with the Google button widen CSP (`script-src https://accounts.google.com/gsi/client`, `frame-src` and `connect-src https://accounts.google.com/gsi/`, `style-src https://accounts.google.com/gsi/style`) and set `Referrer-Policy: strict-origin-when-cross-origin`. `helper.page` alone adds `connect-src wss://generativelanguage.googleapis.com`, `media-src blob:`, and `Permissions-Policy: microphone=(self)`. All other pages keep the strict default headers. No `unsafe-inline` anywhere.

### 5.10 Limits and counts

- **Plans:** `PLANS_JSON` maps a plan to `projects`, `extras`, `clients` (default 200) and `versions` (default 50), and must contain `free`; an unknown
  plan falls back to it with a logged warning. `extras` counts every version and noted item, all states. Checked inside the inserting transaction;
  a refused form keeps what was typed. Version states are worked out in one pass over the rows (`items.later_by_id`).
- **Counts:** `first_sent_at` and `first_approval_at` (extras, not scopes), `first_billed_at`, and `week4_active_at`: a signed-in request from day 21 up to day 28
  after sign-up. All set once. Session upkeep and this last stamp are the only things any GET writes.
- **`report`** prints per channel: workspaces, first extra sent, first approval, first billed, workspaces at least 28 days old, active in week 4. Deleted
  workspaces are not counted, and the output says so.

### 5.11 Export and deletion

- **Export:** one at a time per workspace (a file lock; 429 for a second), written row by row in one read transaction to an unlinked file in `DATA_DIR` and streamed from it: a ZIP with `data.json` and `csv/<table>.csv` for `workspaces` and every table with a `workspace_id` (items as `items_now` shows them, and `set_asides` with the reason). Left out: hashes, nonces, sessions, form keys.
- **Deletion:** the page offers the export and says client links and records go too. After business name and password, `DELETE FROM workspaces` cascades; then
  `wal_checkpoint(TRUNCATE)`, clear the cookie, `/goodbye`. All or nothing: an owner cannot drop one awkward record.
- The client's confirmed page therefore says "This link works as long as {business} keeps its account here. Print or save your own copy." instead of
  the spec's "It will always show what you agreed", which we cannot promise.

**What remains** (the privacy page must state it):

| What | Contains | Until |
|---|---|---|
| Backups, here and copied elsewhere | Everything, as of the backup | `BACKUP_DAYS` plus one day, if the job and the same limit on copies are kept |
| Request logs | Time, IP address, workspace number, route pattern, status | 180 days (operator's log setting) |
| Signed-in browsers | A hashed random value | A year, or recovery, reset or restore |
| Throttle records | Hashed keys | One day after the last attempt, at the next backup or `init` |
| Files and messages people kept | Whatever they took | Outside our control |

## 6. Time and language

`clock.py` has `now()` (epoch) and `today()` (date in `APP_TZ`); nothing else reads the clock.

All interface text, messages included, is in `text/en.py`: one flat dict of key → string, plus month names. `t(key, **values)` formats it; a missing key
raises. Counts use `.one` and `.other`. JS reads its text from `data-` attributes. Hindi later means `text/hi.py` and a way to choose it. Logs, CLI output
and export column names stay in English.

## 7. Security

| Threat (STRIDE) | Control |
|---|---|
| Spoofing | `scrypt:32768:8:3` through `werkzeug.security`; dummy hash for unknown names; throttling; 130-bit link tokens |
| Tampering | Section 3 triggers; `shown` check; CSRF; Jinja autoescape, no `\|safe`; bound SQL parameters |
| Repudiation | Approval with name, time and what was shown; its limit is stated in 5.5 |
| Information disclosure | Default-deny login check; 5.8; `Cache-Control: private, no-store` on all non-static responses; tokens never logged |
| Denial of service | Proxy buffering of requests and responses, and timeouts (9), throttling, body cap, limits on everything that grows, one export at a time, question caps |
| Elevation | A link gives one item and three POSTs; it never creates a session |

- **Access:** one `before_request` hook; only endpoints in a `PUBLIC` set skip login. `next` must start with a single `/` and hold no backslash or control character.
- **Cookies:** `ws_session`, HttpOnly, SameSite=Lax, Secure when `PUBLIC_URL` is https, Path = prefix or `/`. No Flask signed session, no `SECRET_KEY`.
- **CSRF, signed in:** a hidden field must equal `sessions.csrf_token`. **Signed out:** it must equal a random `ws_anon` cookie. Constant-time compare.
- **CSRF on `/c/`:** no cookie, because an in-app browser that drops cookies would lose a real yes. The secret path is the token: another site cannot post
  without knowing it, and `shown` can only come from reading the page. As a second layer, answer 403 when `Sec-Fetch-Site` is present and is neither `same-origin` nor `none`.
- **Preview robots:** GET and HEAD on `/c/` write nothing: no session upkeep, throttle row or "seen" mark. Pages send `X-Robots-Tag: noindex, nofollow`.
- **Throttle:** failures in `attempts` under hashed keys, inserted before checking and deleted on success; a refused try records nothing. IPv6 is
  counted by its /64. Sign-in: name + IP 8 per 15 min, IP 60 per 15 min, name 50 per hour; a browser that has signed in to that business before
  (`ws_device` cookie, `devices` table) is counted on its own instead, 8 per 15 min. Recovery: name + IP 8 and IP 60 per 15 min, none by name alone.
  Passwords typed by someone signed in: 8 per 15 min for that session. Sign-up 10 posts per IP per hour. Client questions 10 per item and 60 per
  IP per hour. Then 429.
- **Password races:** sign-in, password change, new recovery code, recovery and deletion check again, inside the write transaction, that the
  stored hash is still the one that was verified (and the session still exists).
- **CSP:** `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'`. No inline script, `style=` or `on…=`.
- **Other headers:** `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`, and HSTS for one year when https.
- **Logs:** one JSON line per request to stderr: the fields in 5.11 plus duration. Never the real path, query, form values or names. For an unhandled error log
  the type and stack locations, **not its message**. gunicorn's and nginx's access logs are off, and nginx logs nothing for `/c/`.
- **At rest:** umask 077, non-root user. SQLite is not encrypted: the README covers disk encryption and encrypting backups before copying them.

## 8. Configuration

| Variable | Default | Meaning |
|---|---|---|
| `DATA_DIR` | `./data` (`/data` in Docker) | Link key, export locks, backups |
| `MONGO_URL` | `mongodb://127.0.0.1:27017` | MongoDB connection string (never logged or shown) |
| `MONGO_DB` | `vachandesk` | MongoDB database name |
| `PUBLIC_URL` | `http://localhost:8000` | Exact address users open. Its path is the URL prefix; its scheme sets Secure and HSTS; it builds client links |
| `PROXY_HOPS` | `0` | Trusted reverse proxies (usually 1): `ProxyFix(x_for=N, x_proto=0, x_host=0)`. If 0 behind a proxy, all users share one IP and one throttle |
| `BIND` | `127.0.0.1:8000` (`0.0.0.0:8000` in Docker) | gunicorn address |
| `WEB_WORKERS` / `WEB_THREADS` | `2` / `4` | gunicorn |
| `APP_TZ` | `Asia/Kolkata` | Service time zone |
| `OPEN_SIGNUP` | `1` | `0` = a code is needed |
| `SIGNUP_CODES` | empty | `CODE:channel,CODE:channel`; codes `[A-Z0-9-]{4,40}`, labels `[a-z0-9-]{1,30}`, `none` reserved |
| `PLANS_JSON` | `{"free":{"projects":50,"extras":1000}}` | Limits; optional `clients` (200), `versions` (50) |
| `OPERATOR_NAME`, `OPERATOR_CONTACT` | empty | On `/privacy`; `init` warns when empty |
| `BACKUP_DAYS` | `7` | Age at which backups are deleted |

Invalid values stop start-up with a one-line reason. A small WSGI wrapper sets `SCRIPT_NAME` to the prefix and removes it from `PATH_INFO` if present, so
it works whether or not the proxy strips it. All links use `url_for`.

## 9. Operations

- **Start:** `flask --app app init && gunicorn -c gunicorn.conf.py 'app:create_app()'`, the same in Docker and systemd.
- **`init`:** creates directories (0700) and, if missing, `link.key` (32 random bytes, 0600; warns if sent items already exist), creates
  MongoDB indexes and migrates older workspace documents, then deletes expired sessions, stale devices, throttle records over a day old,
  orphan export locks, and expired backups.
- **Migrations:** `migrations/NNN_name.sql`, applied in order above each workspace document's `schema` version by filling a memory database
  of its old version, running the later files, and saving. If any document will change, a backup is written first. Forward only. The app will
  not start if the versions differ.
- **`reset-owner`:** disables the old password and recovery code, ends all sessions and devices (inside `tx` before saving), prints a new code.
- **`after-restore`:** a backup has forgotten later changes, so this ends all sessions, devices and throttle records, disables every password
  and recovery code until `reset-owner`, cuts every sent link not yet approved and withdraws the open ones. Home then lists "Send these links again".
- **`backup`:** writes `backups/<stamp>.jsonl.gz` (Extended JSON: schema version first, one workspace document per line without its lease,
  counter last; no sessions), after cleaning up like `init`. Safe while running. Run it every 6 hours. Copy the files, encrypted, to another
  machine in India. **Keep a copy of `link.key` elsewhere**, not beside the backups.
- **`restore FILE`:** restores a `.jsonl.gz` backup into an empty database; refuses otherwise.
- **Restore:** stop the app, provide an empty MongoDB database and a new `DATA_DIR` with `link.key`, run `restore FILE`, `init`, then
  `after-restore`, delete again any workspace deleted since (the logs show its number), start, then `reset-owner` for each owner. README has
  the full steps, including links withdrawn or cut off since the backup.
- **Proxy:** required, and it must buffer both requests and responses: gunicorn holds a thread for as long as a connection lasts and has no
  timeout for a slow body, so slow senders or slow readers would stall it. nginx is the only supported proxy. `deploy/nginx.conf` buffers both,
  spooling large ones to a private folder beside `DATA_DIR` (they hold client data), times out slow senders and limits connections per address.

## 10. Decisions

| Decision | Instead of | Why, and the cost |
|---|---|---|
| One `items` table for scope, extra and noted | Three tables | One state machine, one client page; some columns serve one kind |
| A set-aside row beside the item, read through a view | Editing the status; deleting | The record stays byte for byte; a forgotten query undercounts instead of reviving a stranger's yes |
| A row per version | Edit plus history | Sent rows can be frozen by triggers |
| Live totals while open, frozen at the yes, checked by `shown` | Totals frozen at sending; or trusting the form | No yes to a stale total; rarely, a client must tap twice |
| Expiry worked out, not stored | Nightly job | Exact at midnight, nothing to fail |
| Token derived from a key, hash stored | Plain token; new link per copy | 5.5; one key file to look after |
| No cookie on client pages | Double-submit cookie | Never loses a real yes; the secret link is the protection |
| Client's no outweighs the note | Note keeps counting | The total stays honest |
| Delivery date locks with price and scope | Always editable | Clients said yes to dates built on it |
| Triggers as well as code checks | Code only | A bug cannot rewrite a yes; later migrations of these tables need care |
| Login and business in one row | Users table | One login per workspace; team logins would need a migration |
| SQLite, one host; server-side sessions; text in a dict; counts as stamps | Postgres; signed cookies; gettext; event log | Little to run; ends at one machine |
