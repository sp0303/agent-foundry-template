# SmritiCare: architecture

Scope comes from [prd.md](prd.md); look, page order and wording from `../design/spec.md`.
This file wins on routes, data and behaviour; section 11 settles where the design differs.

## 1. Boundary

**In:** PRD items 1-15 (A1-A18), plus what makes them usable: correcting typing mistakes in medicines, reopening a
visit completed by mistake, renaming and merging doctors, deleting a person or report, operator commands.

**Out:** the PRD's Stage 2 and "Not in this version" list, plus several owners per family, ownership transfer, one login
in several families, a second language (only prepared for), per-family time zones, an operator web page,
a breached-password check, offline use.

## 2. Components

```
phone browser --HTTPS--> reverse proxy (TLS) --HTTP--> gunicorn (2 workers x 4 threads, gthread)
                                                         Flask app "smriticare"
                                                           before_request: session, access, CSRF
                                                           route modules -> store.py -> db.py (MongoDB + in-memory SQLite)
                                                                         -> files.py -> uploads/
operator / cron --> flask --app smriticare init | backup | restore | reset-owner | report
```

One host, one MongoDB database (`MONGO_URL`, `MONGO_DB`), and one `DATA_DIR`:

```
DATA_DIR/uploads/<family_id>/<32 hex>.<pdf|jpg|png>    files are never overwritten
DATA_DIR/tmp/                                          uploads and exports in progress
DATA_DIR/backups/
DATA_DIR/locks/                                        one export lock per family
```

## 3. Data

Storage is MongoDB (single server, no multi-document transactions). One document per family in the
`families` collection holds all of that family's relational rows (`_id`, `rev`, `schema`, `tables`,
`seq`, `lease`). Each request loads the family document into an in-memory SQLite database with the
full relational schema (`query_only=ON` outside writes), so SQL checks and foreign keys stay intact.
Writes run inside a short leased `db.tx(...)` and save back as one replacement of the document.
SQLite never touches disk.

MongoDB collections:
- `families`: `{_id: int, rev, schema, tables: {name: [row, ...]}, seq: {name: int}, lease: {token, until}}`.
  Unique indexes on `tables.users.google_sub` and `tables.invites.token_hash` (partial, only where present).
- `sessions`: `_id` = `token_hash`, `user_id`, `family_id`, `csrf_token`, `flash`, `created_at`, `last_seen_at`, optional `acting` (family_id).
  Indexes on `user_id` and `family_id`.
- `pending_logins`: `{_id: key_hash, sub, email, name, kind, invite_token?, code?, next?, expires_at}` (15 min lifetime).
- `used_nonces`: `{_id: nonce_hash, at}` (one-time Google sign-in nonce protection).
- `blocked`: `{_id: email, at}` (blocked Google emails).
- `throttle`: `{_id: key, hits: [{id, at}], last}` (atomic updates per key; 60 sign-in attempts per IP in 15 minutes).
- `ai_months`: `{_id: month, reads}` (atomic increment below limit).
- `meta`: `{_id: "schema", version}` and `{_id: "family_id", value}`.

Ids of every `AUTOINCREMENT` table except `families` start at `family_id * 1_000_000`. Migration
`004_mongo.sql` drops `sessions`, `attempts`, and `ai_months` from the SQLite schema (`user_version = 4`).
Migration `005_google.sql` replaces passwords and recovery codes with Google login (`google_sub`, `email`, `user_version = 5`).

Instants are INTEGER UTC epoch seconds (`*_at`). Calendar dates are local `YYYY-MM-DD` (`*_date`), times
local `HH:MM`. Quantities are INTEGER thousandths (`*_milli`; half a tablet = 500), so no float rounding
reaches a run-out date.

```sql
CREATE TABLE families (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  plan TEXT NOT NULL DEFAULT 'free',
  channel TEXT NOT NULL DEFAULT 'none',         -- label of the sign-up code used
  first_brief_at INTEGER,                       -- the *_at below are set once, for operator counts
  first_brief_visit_id INTEGER,                 -- plain number, no foreign key
  first_wrapup_at INTEGER,
  second_member_at INTEGER,
  second_visit_brief_at INTEGER,
  created_at INTEGER NOT NULL
);
CREATE TABLE users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
  login_name TEXT NOT NULL UNIQUE,              -- stored lower case
  display_name TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('owner','member')),
  recovery_hash TEXT,                           -- owner only
  must_change_password INTEGER NOT NULL DEFAULT 0,
  consent_version TEXT NOT NULL,
  consented_at INTEGER NOT NULL,
  created_at INTEGER NOT NULL,
  CHECK ((role = 'owner') = (recovery_hash IS NOT NULL))
);
CREATE UNIQUE INDEX one_owner ON users(family_id) WHERE role = 'owner';
CREATE INDEX users_family ON users(family_id);
CREATE TABLE sessions (
  token_hash TEXT PRIMARY KEY,                  -- sha256 hex of the cookie value
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  csrf_token TEXT NOT NULL,
  flash TEXT,                                   -- one pending message key
  created_at INTEGER NOT NULL,
  last_seen_at INTEGER NOT NULL
);
CREATE INDEX sessions_user ON sessions(user_id);
CREATE TABLE invites (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
  token_hash TEXT NOT NULL UNIQUE,
  created_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL,
  used_at INTEGER
);
CREATE INDEX invites_family ON invites(family_id);
CREATE TABLE attempts (key TEXT NOT NULL, at INTEGER NOT NULL);
CREATE INDEX attempts_key ON attempts(key, at);
CREATE TABLE used_forms (                       -- makes double taps and retries harmless
  family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
  key TEXT NOT NULL,
  at INTEGER NOT NULL,
  PRIMARY KEY (family_id, key)
);

CREATE TABLE persons (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  birth_year INTEGER,
  sex TEXT CHECK (sex IN ('female','male','other')),
  blood_group TEXT CHECK (blood_group IN ('A+','A-','B+','B-','AB+','AB-','O+','O-')),
  allergies TEXT, conditions TEXT,
  emergency_name TEXT, emergency_phone TEXT,
  consent_basis TEXT NOT NULL CHECK (consent_basis IN ('patient_agreed','decides_for_patient')),
  consent_by TEXT NOT NULL,                     -- display name of who confirmed
  consent_version TEXT NOT NULL,
  consent_at INTEGER NOT NULL,                  -- also when "18 or older" was ticked
  created_at INTEGER NOT NULL,
  UNIQUE (id, family_id)
);
CREATE INDEX persons_family ON persons(family_id);

CREATE TABLE doctors (                          -- one row per doctor per family
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
  name TEXT NOT NULL,                           -- as typed, e.g. "Dr Sudha Menon"
  name_key TEXT NOT NULL,                       -- normalised, see 5.2
  created_at INTEGER NOT NULL,
  UNIQUE (id, family_id),
  UNIQUE (family_id, name_key)
);

CREATE TABLE visits (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family_id INTEGER NOT NULL,
  person_id INTEGER NOT NULL,
  doctor_id INTEGER NOT NULL,
  specialty TEXT, place TEXT,
  visit_date TEXT NOT NULL, visit_time TEXT,
  reason TEXT, tell_doctor TEXT,
  status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned','completed')),
  completed_at INTEGER,
  doctor_said TEXT,
  medicines_reviewed INTEGER NOT NULL DEFAULT 0, -- "Did any medicine change?" was answered
  details_done INTEGER NOT NULL DEFAULT 0,       -- "Nothing more to add"
  created_at INTEGER NOT NULL,
  UNIQUE (id, family_id),
  CHECK ((status = 'completed') = (completed_at IS NOT NULL)),
  FOREIGN KEY (person_id, family_id) REFERENCES persons(id, family_id) ON DELETE CASCADE,
  FOREIGN KEY (doctor_id, family_id) REFERENCES doctors(id, family_id)
);
CREATE INDEX visits_person ON visits(person_id, status, visit_date);
CREATE INDEX visits_family ON visits(family_id, status, visit_date);
CREATE INDEX visits_doctor ON visits(doctor_id);

CREATE TABLE medicines (                        -- current state
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family_id INTEGER NOT NULL,
  person_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  strength TEXT, pattern TEXT,
  units_milli INTEGER CHECK (units_milli > 0),  -- per day; NULL = as needed / unknown
  purpose TEXT, prescriber TEXT,                -- prescriber is free text; known doctors are suggested
  start_date TEXT,                              -- NULL = not known
  status TEXT NOT NULL DEFAULT 'current' CHECK (status IN ('current','stopped','void')),
  stock_milli INTEGER CHECK (stock_milli >= 0),
  stock_date TEXT,
  created_at INTEGER NOT NULL,
  UNIQUE (id, family_id),
  CHECK ((stock_milli IS NULL) = (stock_date IS NULL)),
  FOREIGN KEY (person_id, family_id) REFERENCES persons(id, family_id) ON DELETE CASCADE
);
CREATE INDEX medicines_person ON medicines(person_id, status);
CREATE INDEX medicines_family ON medicines(family_id, status);
CREATE TABLE medicine_events (                  -- append-only
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family_id INTEGER NOT NULL,
  medicine_id INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN
    ('started','changed','stopped','corrected','stop_undone','voided')),
  event_date TEXT,                              -- NULL only for started with unknown date
  reason TEXT,
  name TEXT NOT NULL, strength TEXT, pattern TEXT, units_milli INTEGER,  -- values AFTER the event
  purpose TEXT, prescriber TEXT, start_date TEXT,
  visit_id INTEGER,                             -- set when recorded in that visit's wrap-up
  source TEXT NOT NULL DEFAULT 'typed'          -- 'photo' = read from a photo, confirmed by recorded_by
    CHECK (source IN ('typed','photo')),        -- this version only ever writes 'typed'
  recorded_by TEXT NOT NULL,                    -- display name at the time
  created_at INTEGER NOT NULL,
  CHECK (event_date IS NOT NULL OR kind = 'started'),
  FOREIGN KEY (medicine_id, family_id) REFERENCES medicines(id, family_id) ON DELETE CASCADE,
  FOREIGN KEY (visit_id, family_id) REFERENCES visits(id, family_id)
);
CREATE INDEX events_medicine ON medicine_events(medicine_id, id);
CREATE INDEX events_visit ON medicine_events(visit_id);

CREATE TABLE reports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family_id INTEGER NOT NULL,
  person_id INTEGER NOT NULL,
  visit_id INTEGER,                             -- the visit it came from (prescription photo)
  title TEXT NOT NULL,
  report_date TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('blood','scan','heart','prescription','hospital','other')),
  stored_name TEXT NOT NULL UNIQUE,
  mime TEXT NOT NULL CHECK (mime IN ('application/pdf','image/jpeg','image/png')),
  size_bytes INTEGER NOT NULL,
  uploaded_by TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  UNIQUE (id, family_id),
  FOREIGN KEY (person_id, family_id) REFERENCES persons(id, family_id) ON DELETE CASCADE,
  FOREIGN KEY (visit_id, family_id) REFERENCES visits(id, family_id)
);
CREATE INDEX reports_person ON reports(person_id, report_date);
CREATE INDEX reports_family ON reports(family_id);
CREATE INDEX reports_visit ON reports(visit_id);
CREATE TABLE visit_reports (                    -- reports chosen to take to a visit (brief)
  visit_id INTEGER NOT NULL,
  report_id INTEGER NOT NULL,
  family_id INTEGER NOT NULL,
  PRIMARY KEY (visit_id, report_id),
  FOREIGN KEY (visit_id, family_id) REFERENCES visits(id, family_id) ON DELETE CASCADE,
  FOREIGN KEY (report_id, family_id) REFERENCES reports(id, family_id) ON DELETE CASCADE
);
CREATE INDEX visit_reports_report ON visit_reports(report_id);

CREATE TABLE questions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family_id INTEGER NOT NULL,
  person_id INTEGER NOT NULL,
  text TEXT NOT NULL,
  asked_by TEXT NOT NULL,
  answer TEXT,                                  -- NULL = open
  answered_visit_id INTEGER,
  answered_at INTEGER,
  created_at INTEGER NOT NULL,
  CHECK ((answer IS NULL) = (answered_at IS NULL)),
  FOREIGN KEY (person_id, family_id) REFERENCES persons(id, family_id) ON DELETE CASCADE,
  FOREIGN KEY (answered_visit_id, family_id) REFERENCES visits(id, family_id)
);
CREATE INDEX questions_person ON questions(person_id, answered_at);
CREATE INDEX questions_visit ON questions(answered_visit_id);
CREATE TABLE follow_ups (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family_id INTEGER NOT NULL,
  person_id INTEGER NOT NULL,
  visit_id INTEGER,
  task TEXT NOT NULL,
  owner_name TEXT NOT NULL,                     -- free text; member names are suggested
  due_date TEXT NOT NULL,
  done_at INTEGER, done_by TEXT,
  created_at INTEGER NOT NULL,
  FOREIGN KEY (person_id, family_id) REFERENCES persons(id, family_id) ON DELETE CASCADE,
  FOREIGN KEY (visit_id, family_id) REFERENCES visits(id, family_id)
);
CREATE INDEX follow_ups_family ON follow_ups(family_id, done_at, due_date);
CREATE INDEX follow_ups_visit ON follow_ups(visit_id);
```

**Connection:** one per request, `isolation_level=None`, `foreign_keys=ON`, `busy_timeout=5000`,
`journal_mode=WAL`, `synchronous=FULL`, `secure_delete=ON`. Every write runs inside `with tx():`
(`BEGIN IMMEDIATE`, commit, rollback on any exception). Hash passwords before opening it.

**Double taps:** every form that creates family records carries a random `form_key`. Its transaction first inserts the key into
`used_forms`; if it is already there, change nothing and answer 303 as if saved (to the parent page).

**Input limits** (trim; strip control characters, except newlines in long text; blank becomes NULL):

| Fields | Limit |
|---|---|
| Names, titles, strength, pattern, doctor, specialty, place, phone | 120 characters |
| Reasons, purpose, questions, follow-up tasks | 500 |
| Allergies, conditions | 1,000 |
| `tell_doctor`, answers | 2,000 |
| `doctor_said` | 5,000 |
| Birth year | 1900 to this year − 18 (adults only) |
| Units per day; stock | 0.01-100; 0-10,000; at most 3 decimals |

Migration 002 adds the one later table:

```sql
CREATE TABLE edits (family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, row_id INTEGER NOT NULL, by_name TEXT NOT NULL, at INTEGER NOT NULL,
  PRIMARY KEY (family_id, kind, row_id));    -- who last saved a shared record (5.12)
```

Migration 003 adds reading a slip (`docs/task-ai.md`):

```sql
ai_consents(id, family_id, company, country, retention, version, given_by, given_at,
            withdrawn_by, withdrawn_at)                 -- one active row per family
slip_reads(id, family_id, report_id UNIQUE, status 'running'|'unconfirmed', draft, started_at)
ai_family_days(family_id, day, reads)                   -- daily limit
ai_months(month, reads)                                 -- service-wide budget
```

A draft is dropped after 7 days, a `running` row after 90 seconds. `medicine_events.source` is `photo`
for what was saved from a slip.

## 4. Routes

Paths sit under the optional URL prefix. "User" = any logged-in member. Every id is looked up inside the caller's
family. A route id that is zero or too large for the database is a 404 (`forms.row_id` parses every id). POST success answers 303 unless noted. Common errors, not repeated below: logged out → 303 to `/login?next=…`
for **every** non-public path, known or not; bad CSRF → 400; invalid fields → 400 with the form refilled; unknown or
another family's id → 404; member on an owner route → 403.

| Method | Path | Who | Purpose | Specific errors |
|---|---|---|---|---|
| GET | `/healthz` | public | 200 `{"status":"ok"}` after `SELECT 1` and a writable `DATA_DIR` | 503 |
| GET | `/static/...` | public | CSS, JS, icons | |
| GET | `/welcome` | public | Landing page. `/` when logged out redirects here, the only exception to the login redirect | |
| GET | `/sample` | public | Sample brief | |
| GET | `/privacy` | public | Consent and privacy text, operator contact | |
| GET, POST | `/signup` | public | Create family and owner; `?code=` is carried in the form. POST shows the recovery code once (200), leading to `/start` | 400 bad code or name taken; 429 |
| GET, POST | `/login` | public | Log in; says "logged out" if a dead session cookie was sent | 400 same message for unknown name and wrong password; 429 |
| POST | `/logout` | user | Delete this session | |
| GET, POST | `/recover` | public | Login name, recovery code, new password; shows a new code once (200) | 400 generic; 429 |
| GET, POST | `/join/<token>` | public | Accept an invite; a valid one shows the owner's and family's names | 410 used, expired or unknown; a logged-in caller is told to log out first |
| GET | `/goodbye` | public | Shown after family deletion | |
| GET | `/` | user | Home (5.10) | |
| GET | `/start` | user | "Is a doctor's visit coming up?" (5.5) | 303 Home if a brief was already opened |
| GET, POST | `/start/person` | user | Step 1 | as above |
| GET, POST | `/start/<person id>/visit`, `/medicines`, `/question` | user | Steps 2-4; the last goes to the brief | as above |
| GET | `/people` | user | Files: one row per person | |
| GET, POST | `/people/new` | user | Add person, with "18 or older" and one of the two confirmations | 409 plan limit |
| GET | `/people/<id>` | user | Person's file: contents page with counts | |
| GET, POST | `/people/<id>/edit` | user | Edit details | |
| GET, POST | `/people/<id>/delete` | owner | Confirm by typing the person's name; removes records and files | |
| GET | `/people/<id>/medicines` | user | Buy soon, current, stopped; void ones listed last, closed | |
| GET, POST | `/people/<id>/medicines/new` | user | Add; `?from=<medicine id>` prefills to start a stopped one again; "Save and add another" returns here | |
| GET | `/medicines/<id>` | user | One medicine, its history and run-out date | |
| GET, POST | `/medicines/<id>/change` | user | New strength, pattern or units; date, reason, changed by | 409 stale form or not current |
| GET, POST | `/medicines/<id>/stop` | user | Stop with date and reason | 409 stale form or not current |
| GET, POST | `/medicines/<id>/correct` | user | Fix a typing mistake; not a treatment change | 409 stale form or void |
| POST | `/medicines/<id>/undo-stop` | user | Stopped by mistake | 409 not stopped |
| POST | `/medicines/<id>/void` | user | Entered by mistake; kept in history, hidden elsewhere | |
| POST | `/medicines/<id>/stock` | user | Set count and count date (default today) | 409 not current |
| GET | `/people/<id>/reports` | user | List | |
| GET, POST | `/people/<id>/reports/new` | user | Upload | 400 type or size; 409 storage limit; 413; 507 disk nearly full |
| GET, POST | `/reports/<id>/edit` | user | Title, date, type | |
| GET | `/reports/<id>/file` | user | View inline; `?download=1` downloads | 404 also if the file is missing (logged) |
| POST | `/reports/<id>/delete` | user | Delete record and file | |
| GET, POST | `/people/<id>/questions` | user | Open and answered; add | |
| POST | `/questions/<id>/edit` | user | Edit the text; also the answer, once answered | |
| POST | `/questions/<id>/delete` | user | Delete an open question | 409 answered |
| GET | `/people/<id>/visits` | user | List, newest first | |
| GET, POST | `/people/<id>/visits/new` | user | Add a visit; past dates allowed | |
| GET | `/visits/<id>` | user | Before or after view by status; when completed, includes the wrap-up as text | |
| GET, POST | `/visits/<id>/edit` | user | Details, including the doctor | |
| POST | `/visits/<id>/reports` | user | Replace the set of reports chosen for the brief | |
| POST | `/visits/<id>/delete` | user | Cancel a planned visit | 409 completed, or records are linked to it |
| GET | `/visits/<id>/brief` | user | The brief, with its text version | 303 to the visit if completed |
| GET | `/visits/<id>/wrap-up` | user | Wrap-up page (5.6) | |
| POST | `/visits/<id>/wrap-up/photo`, `/said`, `/medicines`, `/answers`, `/follow-ups`, `/next`, `/finish` | user | Save one part; back to the wrap-up page | 400 visit date in the future, or nothing entered; 409 stale; photo: as for reports |
| POST | `/visits/<id>/reopen` | user | Back to planned; keeps everything recorded | 409 not completed |
| GET | `/visits/<id>/calendar.ics`, `/follow-ups/<id>/calendar.ics` | user | Calendar file (5.7) | |
| GET | `/doctors` | user | The family's doctors; linked from Family | |
| GET, POST | `/doctors/<id>/edit` | user | Rename, or "same doctor as …" to merge | 409 name belongs to another doctor: offer the merge |
| GET | `/follow-ups` | user | Overdue, coming up, done | |
| POST | `/people/<id>/follow-ups` | user | Add | |
| GET, POST | `/follow-ups/<id>/edit` | user | Edit | |
| POST | `/follow-ups/<id>/done`, `/undone`, `/delete` | user | Mark or remove; `done` is idempotent | |
| GET | `/family` | user | Members, plan use, links; owner also sees invites and actions | |
| POST | `/family/rename` | owner | Rename | |
| POST | `/family/invites` | owner | Create; shows the link once (200) | |
| POST | `/family/invites/<id>/delete` | owner | Withdraw an unused invite | |
| GET, POST | `/family/members/<id>/remove` | owner | Confirm, remove member | 409 target is the owner |
| POST | `/family/members/<id>/reset-password` | owner | Shows a temporary password once (200) | 409 target is the owner |
| GET | `/family/export` | user | ZIP download | |
| GET, POST | `/family/delete` | owner | Shows counts; family name and password to confirm | 400; 429 |
| GET, POST | `/account` | user | Display name | |
| GET, POST | `/account/password` | user | Current and new password; ends the user's other sessions | 400; 429 |
| POST | `/account/recovery-code` | owner | Password; shows a new code once (200) | 400; 429 |

Only when a provider and the three notice facts are set; otherwise 404 (`slip.py`, `confirm.py`, `ai/`):

| Method | Path | Who | Purpose | Specific errors |
|---|---|---|---|---|
| GET, POST | `/family/ai` | owner | Notice and turn on | 400 box not ticked |
| POST | `/family/ai/off` | owner | Withdraw consent, delete all drafts | |
| POST | `/reports/<id>/read` | user | One read; answers 303 to the screen, with `?result=` on failure | 404 unless opted in and a JPG or PNG prescription |
| GET, POST | `/reports/<id>/slip` | user | Photo and read button, or the confirm screen; save ticked lines | 400, 409 nothing saved |
| GET, POST | `/reports/<id>/slip/discard` | user | Confirm, delete the draft | |

Two lock files in `DATA_DIR/locks` allow two reads at once across workers. The provider is called
outside any transaction, once, with a total deadline and no retry.

## 5. Algorithms

### 5.1 Medicine history

`medicines` holds the present; `medicine_events` records how it got there. Only `medicines.py` writes either,
always both in one transaction.

- **started:** `event_date = start_date`. Blank means "long-standing or not known" and is never listed as a change.
- **changed:** strength, pattern or units must differ, else 400. "Changed by", if filled, becomes the prescriber.
- **stopped:** the reason is prompted, not required. To restart, add the medicine again.
- **corrected, stop_undone, voided:** dated today. Name, purpose and start date change only by `correct`.
  A correction is not a change (5.2). History keeps the original.
- **Dates:** a change or stop is ≤ today and ≥ the start date and the latest remaining change or stop.
  A corrected start date is ≤ today and ≤ the first later change. One function (`history_clash`) checks this after every
  event written or moved, inside the transaction, so a save that would break it changes nothing.
- **Stale forms:** change, stop and correct forms carry the medicine's latest event id; if it has moved on, answer 409
  saying who changed it (5.12). What was typed is kept, and fields left alone show the present values (strength on its own; pattern and units
  as one group). A wrap-up row that conflicts follows the same rule.
- **Pattern and units:** if the pattern is 3 or 4 numbers joined by `-` (`1-0-1`, `0.5-0-0.5-0`), units per day equal their
  sum: blank is filled in, a mismatch is a 400. Any other pattern is free text.
- **Stock on a change:** new strength clears the stock (old tablets no longer match). If only units changed and
  `stock_date ≤ change date`, set stock to `max(0, stock − old_units × days between)` and `stock_date` to the change
  date, counting as-needed use (no units) as zero. The run-out date is labelled an estimate. A correction leaves stock alone.
- **Already on the list:** adding a medicine whose normalised name (5.2) matches a current one is a 409 with "Already on the
  list. Same medicine?" and a box to add it anyway. This holds on the add page, in the wrap-up, in first steps and when undoing a stop.
- **Names:** a medicine or doctor name needs at least one character that is not punctuation, a symbol or a space.

### 5.2 Doctors, and changes since the last visit

**One doctor, one row; two doctors with one name stay two.** Visit forms offer the family's known doctors as a list plus "someone new" with a name box. A new name reuses an existing
doctor if `name_key` matches: casefold, turn punctuation into spaces, drop a leading `dr`, `doctor` or `डॉ`, collapse spaces. "Dr. Menon" and
"menon" match; "Sudha Menon" does not, so `/doctors/<id>/edit` can merge two rows (move the visits, delete the empty row). If the typed
specialty or place differs from the matching doctor's latest, or that doctor has neither and one is typed, or several doctors match and no typed detail picks one, the page asks
"Same doctor?" (409) and saves nothing until answered. "Same" fills in missing details. A different doctor gets `name_key` `menon#2` and so on, and is listed with
specialty or place. A visit form that picks a doctor from the list and also carries a different typed name is a 400. Specialty and place
are kept per visit and prefilled from that doctor's latest visit. Whenever a visit's doctor changes or a visit is deleted, delete doctors left without visits.

**The visit compared with (`V`)**, for the brief of planned visit `B`, among the person's completed visits, latest by
`(visit_date, visit_time or '00:00', id)`:

1. the latest with `doctor_id = B.doctor_id` → basis `same_doctor`;
2. else the latest with any doctor → basis `other_doctor`; the brief says it is the first visit to B's doctor and names V's;
3. else basis `none`: no earlier visit, no list (A4).

**`timeline(person)`** walks each non-void medicine's events by `id`:

```
started      append Started(date = medicines.start_date, to = values);          cur = values
changed      append Changed(date, reason, from = cur, to = values);             cur = values
corrected    for each corrected field (strength; pattern with units): walk entries backwards, writing the new value
             into them, and stop after the entry that last really changed that field (only its .to).  cur = values
stopped      append Stopped(date, reason, from = cur)
stop_undone  drop the latest Stopped entry
```

It drops any Changed whose `from` and `to` have equal strength, pattern and units. **The brief keeps an entry when:**

```
if event.visit_id == V.id:  keep only if basis == other_doctor     # the same doctor already knows
else:                       keep if date is known and date >= V.visit_date
```

So a change dated on V's day but not recorded in V's wrap-up is kept. List every kept entry, not the net effect, newest first.

Where the pattern does not state units per day ("after breakfast"), units are shown with it: "after breakfast (0.5 a day)".
Correcting a visit's date moves the events (and start dates) recorded in that visit whose date equals the old visit date; the
form says so. A visit with anything recorded as having happened (completed, medicine changes, what the doctor said, answers,
photos, follow-ups) cannot move to a future date: the page says to add a new visit, with the link. Any other move that would
break 5.1's date order is refused in full, naming the medicine and the date; typed text is kept.

**Warning:** for each of the person's completed visits, with any doctor, dated on or after V and with `medicines_reviewed = 0`, warn that its medicine
changes have not been added and the list may be out of date. It stands above any known changes.

### 5.3 Run-out date

```
run_out = stock_date + (stock_milli // units_milli) days      # first day without a full day's doses
last_covered = run_out - 1 day
```

The count is taken as made before that day's doses. No date is shown if the medicine is not current, stock or units
are missing, or the result exceeds 3,650 days.

### 5.4 Brief

`build_brief(store, visit) -> dict` is the only source; the page and `brief_text(dict)` both render it. It is live
data, so only planned visits have one. It holds:

- person: name, age (visit year − birth year), birth year, sex, blood group, allergies, conditions;
- visit: doctor, specialty, place, date, time, reason, `tell_doctor`;
- changes: basis, V's date and doctor, kept entries (possibly none), visits to warn about;
- current medicines: name, strength, pattern, units per day, purpose, prescriber, start date, and "changed" or "started" if in
  the kept entries;
- all open questions, oldest first; chosen reports (date, title, type); prepared date and time.

Text output replaces `* _ ~` and backticks in user text with look-alikes (`∗ ˍ ∼ ˋ`) that WhatsApp does not format; no
character is dropped. The "For, and who prescribed it" column is left out when every row is empty. It sits in a read-only textarea; a button copies it, or selects it if
copying is unavailable. No `wa.me` link: that puts health data in a URL. Nothing is ever cut to fit.

**Sample:** `/sample` renders the same template from a fixed fictional dict, dated relative to today. It never touches the database.
`/welcome` and `/sample` pass a well-formed `?code=` on to their sign-up links.

### 5.5 "I have a visit soon"

Each step saves on its own: person; visit (date from today on); medicine rows (start dates blank); question. Step 1 needs a family with no
person. A later step whose record type already exists for that person skips to the next, so going back or tapping twice adds nothing. Steps 3
and 4 may be skipped. The last goes to the brief of the person's earliest planned visit from today on. While `first_brief_at` is
empty and a person exists, Home links to the first step not filled in, or to the brief.

### 5.6 Wrap-up

Every part is its own form and transaction, so a lost signal costs one part. The page serves planned and completed visits alike,
so details can be added later (A15). Forms work without JS: three blank rows are shown, JS adds more, the server reads up
to 20. Blank rows are ignored, partly filled ones validated.

Each part except `next` and `finish` also completes the visit in the same transaction: `status='completed'`,
`completed_at=COALESCE(completed_at, now)`. A part with nothing in it is a 400. Parts are allowed from the visit's local date on.

| Part | Does |
|---|---|
| `photo` | Section 7 upload; report of type `prescription`, titled from doctor and date, visit's date, `visit_id` set. A camera photo and a chosen file are both kept; if either is refused, neither is. Repeat for more photos |
| `said` | Sets `doctor_said`. The form carries a hash of the text it showed; if that changed, 409 showing both texts |
| `medicines` | "No changes", or changes, stops and additions through `medicines.py` with this `visit_id`, dated to the visit; all or nothing. Sets `medicines_reviewed=1`. If 5.1 refuses the date, the row comes back with a date field. New medicines default to this doctor. A dose typed on a row left "Same" or "Stopped" is asked about, never dropped. Every medicine the page showed (its hidden `seen` field) must come back with an answer, or nothing is saved and the visit is not marked reviewed |
| `answers` | Sets answer, `answered_visit_id`, `answered_at` for non-blank boxes. If someone already saved a different answer, 409 naming them, nothing saved; the box keeps yours, and saving again replaces theirs (or empty it to keep it, even if it is the only box). The same words are ignored |
| `follow-ups` | Adds rows; who defaults to me |
| `next` | Optional next visit (same doctor by default; specialty and place carried over) and optional open question |
| `finish` | Sets `details_done=1`; on a visit that is still planned, 400 |

Medicines and questions must belong to the visit's person, else 404. Reopening resets `status`, `completed_at` and `details_done` only.

`build_summary(store, visit)` and `summary_text(dict)` give the wrap-up as text (A16): person, visit, what the doctor said, `timeline`
entries with this `visit_id` (or whether that part was answered), answers, linked follow-ups with owner and date, the person's next planned
visit, and whether a photo exists.

### 5.7 Calendar files

`calendar.py` builds one `VEVENT` by hand: CRLF, `\ ; ,` and newlines escaped, lines folded at 75 octets without splitting a character,
`UID` `visit-<id>@<host>` or `followup-<id>@<host>`. A timed visit is converted to UTC and lasts an hour; without a time, and for follow-ups, it is
an all-day event. A visit holds the doctor and place only; a follow-up its task only. No alarms.

### 5.8 Family isolation

The one place is `FamilyStore(conn, family_id)` in `store.py`, created by `before_request` as `g.store` from the session's
user. `family_id` never comes from a URL or form.

- `get(table, id)`: `WHERE id=? AND family_id=?`, or 404.
- `insert` sets `family_id` itself; `update` and `delete` add `AND family_id=?` and give 404 on zero rows.
- `query(sql, params)` binds `:fid` and raises if `:fid` is not in the SQL.

Table and column names come from code constants. Raw connections are used only in `db.py`, `store.py`, `auth.py` and
`cli.py`; everything else uses `g.store`, and a test scans the source for exceptions. Behind it, the composite foreign keys make a
cross-family link impossible. Related records named in a form must also match the person; doctors match the family.

### 5.9 Accounts

- **Login name:** lower-cased, `[a-z0-9._-]{3,30}`, unique across the service. **Password:** 10-128 characters, not the login name.
- **Session:** 32 random bytes in the cookie, SHA-256 in the table. Each request joins `sessions` to `users`, so deleting
  either row ends access on the next request. Ends after 30 idle days or 90 days in total; `last_seen_at` is written at most hourly.
- **Removing a member** deletes the user row; sessions cascade. Records and follow-ups keep the display name as text.
- **Reset by owner:** random 12-character password, `must_change_password=1`, that user's sessions deleted. While the flag is set,
  every page redirects to `/account/password`, except logout and static files.
- **Recovery code:** 20 random characters from `23456789ABCDEFGHJKMNPQRSTVWXYZ`, in groups of 4; spaces, dashes and case are ignored; stored as
  SHA-256. Using it sets the password, ends all sessions, replaces the code and logs in.
- **Locked-out owner:** `reset-owner <login>` does the same as a reset by owner, replaces the recovery code, and prints both once. It refuses a
  member's login. The README says to check who is asking first.
- **Sign-up codes:** `SIGNUP_CODES` pairs reusable codes with channel labels. The server compares in constant time, ignoring case, and stores
  the label in `families.channel`. With `OPEN_SIGNUP=0` a valid code is required, and an empty list means nobody can sign up. With open
  sign-up the code is optional and an unknown one counts as `none`, so an old printed card never blocks anyone.
- **Invites:** 32 random bytes in a link built from `PUBLIC_URL`, SHA-256 stored, valid while `now < created_at + 604800`. In one transaction:
  `UPDATE invites SET used_at WHERE token_hash AND used_at IS NULL AND expires_at > now`; if one row changed, insert the member. If the login
  name is taken, roll back, so the link still works.

### 5.10 Home, limits, counts

- **Home:** planned visits from today on; earlier planned visits as "After the visit"; completed visits with `details_done=0` and either no
  `doctor_said` or `medicines_reviewed=0`, as "Add details"; undone follow-ups that are overdue (`due_date < today`) or due by today + 7, with person
  and owner; medicines with `run_out ≤ today + 7`, including dates already past; people.
- **Plans:** `PLANS_JSON` maps a plan to `people` and `storage_mb` and must contain `free`; a family's unknown plan falls back to it with a
  logged warning. Limits are checked inside the inserting transaction: number of persons, and `SUM(size_bytes)` + new file. Lowering a limit
  never hides data.
- **Counts:** set once, in `families`: `first_brief_at` with its visit id, when a brief is shown (not the sample); `second_visit_brief_at`, when a
  *different* visit's brief is shown; `first_wrapup_at`; `second_member_at`, when a join makes two users. This stamp is the only data a
  GET writes besides session upkeep.
- **`report [--signed-up-before DATE]`** prints one row per channel: families, first brief, first wrap-up, second member, second visit's
  brief within 90 days **of sign-up**. The option leaves out families too new for the 90 days. Deleted families are not counted, and
  the output says so.

### 5.11 Export and deletion

- **Export limits:** one export per family at a time (a file lock held until the last byte is sent; a second request gets 429).
  It is refused with 507 if writing it would leave less than `MIN_FREE_MB` free. Each family may hold `MAX_RECORDS` rows per
  table (409 when full).
- **Export:** in one read transaction, write a ZIP to `tmp/`, open it, unlink it, stream it. It holds `data.json` (every row of `families`,
  `users` and each table with a `family_id`), the same as `csv/<table>.csv` (UTF-8 with BOM; cells starting with `= + - @` or tab get a leading
  `'`), and `reports/<person>-<id>/<date>-<title>-<id>.<ext>`, with `/ \ : * ? " < > |` and control characters replaced and names cut to 60
  characters. Left out: hashes, sessions, invites, `used_forms`. A missing file is named in `MISSING.txt` and logged.
- **Family deletion:** the page offers the export first. After name and password, delete the family's persons, then the `families` row, which cascades to the
  rest, in one transaction; then remove `uploads/<family_id>`, run `wal_checkpoint(TRUNCATE)`, clear the cookie, go to `/goodbye`. `init` retries leftover files.
- **Person or report deletion:** commit the database first, then unlink the files.

**What remains after a family is deleted** (the privacy page must state it):

| What | Contains | Until |
|---|---|---|
| Backups, here and copied elsewhere | Everything, as of the backup | `BACKUP_DAYS` plus one day, if the nightly job runs and copies follow the same limit |
| Request logs | Time, IP address, user and family numbers, route pattern, status | 180 days (operator's log setting) |
| Throttle records | Hashed keys | A day after the last attempt, at the next backup or `init` |
| Files relatives downloaded, printed or shared | Whatever they took | Outside our control |

A restore brings back old sessions, invites, members and passwords. The operator runs `end-sessions` (deletes all sessions and
unused invites) and repeats later removals, resets and deletions; the logs show their route and family number. The 2027 rules may
require keeping some data longer: get legal advice before strangers sign up. It may change this table.

### 5.12 No silent overwrites

Edit forms for person, visit, report, question, follow-up, doctor and stock count carry `base`, the values as opened. Saving
compares, inside the write transaction: if the record holds neither `base` nor what was submitted (or `base` is missing), answer
409, save nothing, say who changed what (table `edits`, migration 002: last saver per record), keep what was typed, show the
present values in untouched fields, and let the person save again or leave. Medicine forms use the latest event id (5.1),
"What the doctor said" a hash of the text, answers the rule in 5.6. The reports ticked for a visit are versioned the same way. On any conflict page only the fields this person changed
are written by saving again. All work without JavaScript. `edits` is part of the export.

A form for a record that was removed meanwhile (doctor, question, follow-up and so on) answers 409 and shows what was typed.
Forms carry a hidden `page` field to tell this from a plain unknown id, which stays 404.

## 6. Time and language

`clock.py` has `now()` (epoch) and `today()` (date in `APP_TZ`). Nothing else reads the clock. One zone serves
the whole service; visit dates and times are wall-clock values.

All interface text is in `text/en.py`: one flat dict of key → string, plus month and day names. `t(key, **values)` formats it, in templates and
Python; a missing key raises. Counts use two keys, `.one` and `.other`. Errors and flash messages are raised as keys. JS reads its text
from `data-` attributes. Hindi later means `text/hi.py` and a way to choose it. Log lines, CLI output and export column names stay in English.

## 7. Uploads

1. Request cap 25 MiB, so an 11 MB file reaches our check and gets a readable message; above the cap, a 413 page.
2. Stream to `tmp/<random>`, stopping past 10 MiB (10,485,760 bytes) → 400. Empty → 400.
3. The first bytes alone decide the type: `%PDF-`, `FF D8 FF`, or `89 50 4E 47 0D 0A 1A 0A`. Otherwise 400. The browser's file name
   and type are ignored. Inputs use `accept="image/jpeg,image/png,application/pdf"`, so that iPhones offer JPEG rather than HEIC.
4. 507 if free disk would fall under `MIN_FREE_MB`.
5. fsync, move to `uploads/<family_id>/<32 hex>.<ext>`, then insert the row with the limit check. On any failure, or a used `form_key`, unlink.

Files are served only through the app after `g.store.get`, with the stored MIME type and a cleaned download name. CSP on images is
`default-src 'none'; frame-ancestors 'none'`; on PDFs only `frame-ancestors 'none'`, because stricter policies break browser PDF viewers.

## 8. Security

| Threat (STRIDE) | Control |
|---|---|
| Spoofing | `scrypt:32768:8:3` through `werkzeug.security`; a dummy hash is checked for unknown names; throttling |
| Tampering | CSRF token on every POST; Jinja autoescape, no `\|safe`; bound SQL parameters |
| Repudiation | `recorded_by`, `uploaded_by`, `done_by`, `consent_by`; request log |
| Information disclosure | Default-deny login check; 5.8; `Cache-Control: private, no-store` on all non-static responses; no health data in logs or URLs |
| Denial of service | Throttling, upload cap, plan limits, disk floor |
| Elevation | Role read from the database on each request; one owner-check decorator |

- **Access:** one `before_request` hook; only endpoints in a `PUBLIC` set skip login. `next` must start with a single `/` and hold no
  backslash or control character; otherwise go Home.
- **Cookie:** `smriticare_session`, HttpOnly, SameSite=Lax, Secure when `PUBLIC_URL` is https, Path = prefix or `/`.
- **CSRF:** logged in, a hidden field must equal `sessions.csrf_token`. Logged out, it must equal a random `smriticare_anon` cookie
  with the same attributes. Constant-time compare.
- **No `SECRET_KEY`:** Flask's signed session is unused.
- **Throttle:** failures in `attempts` under hashed keys, inserted before checking and deleted on success. Name + IP 8 per 15 min and
  IP 60 per 15 min are checked first; only tries they let through count towards name 50 per hour, so one address cannot lock a login.
  Login, recovery and password confirmation are counted separately. IPv6 addresses are grouped by /64. Sign-up 10 posts per IP per
  hour. Then 429.
- **Races:** a session is started, or a password or recovery code changed, only if inside the write transaction the stored password
  hash is still the one that was checked.
- **Slow and large bodies:** nginx (or another proxy that buffers both requests and responses), with read
  timeouts and per-IP connection limits, is required, because gunicorn has only a few threads and each slow upload or download
  holds one, so about ten stall the app. gunicorn is never exposed.
  The app refuses bodies over 1 MiB on routes that take no file.
- **CSP on pages:** `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'`.
  So no inline script, `style=` or `on…=`.
- **Other headers:** `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`
  (a file input can still open the camera), and HSTS for one year when https.
- **Logs:** one JSON line per request to stderr with the fields in 5.11 plus duration. Never the real path (it may hold an invite token), query,
  form values, names or file titles. For an unhandled error log the exception type and stack locations, **not its message**, which can quote user
  input. gunicorn's access log is off, and the proxy example turns its off too.
- **At rest:** umask 077, non-root user. SQLite is not encrypted: the README tells the operator to use disk encryption and to encrypt backups
  before copying them off the machine, with one worked example. No code for this.

## 9. Configuration

| Variable | Default | Meaning |
|---|---|---|
| `DATA_DIR` | `./data` (`/data` in Docker) | Database, uploads, backups |
| `PUBLIC_URL` | `http://localhost:8000` | Exact address users open, e.g. `https://example.in/smriticare`. Its path is the URL prefix; its scheme sets Secure and HSTS; it builds invite links |
| `PROXY_HOPS` | `0` | Trusted reverse proxies in front (usually 1): `ProxyFix(x_for=N, x_proto=0, x_host=0)`, for the client IP |
| `BIND` | `127.0.0.1:8000` (`0.0.0.0:8000` in Docker) | gunicorn address |
| `WEB_WORKERS` / `WEB_THREADS` | `2` / `4` | gunicorn |
| `APP_TZ` | `Asia/Kolkata` | Service time zone |
| `OPEN_SIGNUP` | `1` | `0` = a code is needed |
| `SIGNUP_CODES` | empty | `CODE:channel,CODE:channel`; codes `[A-Z0-9-]{4,40}`, labels `[a-z0-9-]{1,30}`, `none` reserved |
| `PLANS_JSON` | `{"free":{"people":5,"storage_mb":300}}` | Limits |
| `OPERATOR_NAME`, `OPERATOR_CONTACT`, `OPERATOR_COUNTRY` | empty | Fill the consent and privacy text, including the complaints contact; `init` warns when empty |
| `MIN_FREE_MB` | `500` | Disk floor for uploads |
| `BACKUP_DAYS` | `7` | Age at which backups are deleted |
| `MAX_RECORDS` | `2000` | Most rows of one kind per family |
| `AI_PROVIDER`, `AI_MODEL`, `AI_API_KEY` | empty | All or none; `fake` alone, on loopback only |
| `AI_COMPANY`, `AI_COUNTRY`, `AI_RETENTION` | empty | The notice; off until all are set |
| `AI_FAMILY_DAILY` / `AI_MONTHLY_BUDGET_INR` / `AI_MAX_COST_INR` / `AI_TIMEOUT_S` | `5` / `500` / `5` / `40` | Limits |

Invalid values stop start-up with a one-line reason. A small WSGI wrapper sets `SCRIPT_NAME` to the prefix and removes it from `PATH_INFO` if
present, so it works whether or not the proxy strips it. All links use `url_for`. With `PROXY_HOPS=0` behind a proxy, all users share one IP
and one throttle: the README must say so.

## 10. Operations

- **Start:** `flask --app smriticare init && gunicorn -c gunicorn.conf.py 'smriticare:create_app()'`, the same in Docker and systemd.
- **`init`:** creates directories (0700), applies migrations, then cleans up: expired sessions, attempts and form keys over a day old, expired
  backups, and upload or `tmp` files over an hour old with no database row; also drafts over 7 days, dead reads and day counts over
  30 days. It warns when a provider is set and a notice fact is empty.
- **Migrations:** `migrations/NNN_name.sql`, applied in order above `PRAGMA user_version`, each in one transaction that also sets the version. An
  existing database is first copied with `VACUUM INTO backups/pre-<version>-<stamp>.db`. Forward only. The app will not start if the version
  differs from the code's.
- **`backup`** (nightly by cron): writes `backups/smriticare-<stamp>/smriticare.db` through SQLite's backup API, hard-links the upload files it lists into
  `uploads/`, then does the same clean-up as `init`. Safe while running. Links take almost no space but share the disk, so copy the folder,
  encrypted, to another machine in India.
- **Restore:** stop the app, set the old `DATA_DIR` aside, **copy** (not move or link) the backup's `smriticare.db` and `uploads/` into a new one, run
  `init` and `end-sessions`, start, repeat later removals, resets and deletions. `end-sessions` also withdraws every AI consent and
  deletes all drafts.
- **`check-slips <dir>`:** the accuracy gate for reading slips (README); counts only.
- **Proxy:** `proxy_read_timeout 75s` for `/reports/<id>/read`.

## 11. Decisions

**Where the design spec is overruled or completed**

| Design spec | Settled |
|---|---|
| Follow-up whose owner left: "No one. Choose who." | Not used. The owner is a name, and it stays |
| "They agreed…" is a required tick | "18 or older" stays a required tick; then a required choice of two: "They agreed…" or "I look after health decisions for them, because they cannot". Neither is preselected. Same in `/start` |
| Person details have no sex field | Optional: Female, Male, Other. On the brief after the age |
| "Doctor" is a text field | List of known doctors plus "someone new"; only the text box when none is known. `/doctors` is linked from Family |
| Two states for changes | Add the first visit to this doctor, in the PRD's words. The "not added" warning can name several visits |
| Completed visit shows "earlier brief content" | Its reason, `tell_doctor` and chosen reports. The medicine list of that day is not stored |
| Losing password and code is final | `reset-owner` on the server. The recovery-code page still says "the only way back in" is the code; soften it to "Without it, you will need our help" |

**Technical choices**

| Decision | Instead of | Why, and the cost |
|---|---|---|
| SQLite, one host | Postgres | Nothing to administer; ends at one machine |
| Current row plus append-only events | Version rows only | Simple reads; only `medicines.py` may write |
| `family_id` everywhere, composite keys, one store | Checks in each route | One place to review; slightly wider tables |
| Server-side sessions | Signed cookies | Instant removal; one small read per request |
| `PUBLIC_URL` sets prefix, scheme and links | Trusting proxy headers | One setting, no host-header attacks; it must be right |
| Removed users are deleted | Disabled flag | Less personal data kept; the login name becomes free |
| Wrap-up saved in parts | One form, one transaction | Survives weak signal; a visit can be half recorded, hence the brief's warning |
| Doctors matched by exact normalised name, merged by hand | Fuzzy matching | Never joins two real doctors by guess; a misspelling needs a merge |
| Last saver kept in `edits` (migration 002); form carries its opening values | A version column on every table | One small table; names who changed what. Not a full edit history |
| Text in one Python dict | gettext | No build step or tools; no translation workflow |
| Counts as stamps on the family | Event log | No activity trail is kept; deleted families leave the counts |
| `medicine_events.source` from the start | Adding it with Stage 2 | Every row says where it came from, history included; one unused value for now |
