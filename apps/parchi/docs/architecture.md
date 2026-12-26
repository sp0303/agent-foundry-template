# Parchi: architecture

Scope comes from [prd.md](prd.md); look, order on the page and wording from `../design/spec.md`.
This file wins on routes, data and behaviour.

## 1. Boundary

**In:** PRD items 1-14, plus what makes them usable: correcting typing mistakes in medicines, reopening a
visit wrapped up by mistake, deleting a person or report, operator commands.

**Out:** the PRD's "Not in this version" list, plus several owners per family, ownership transfer, one login
in several families, a second language (only prepared for), per-family time zones, an operator web page,
a breached-password check, offline use.

## 2. Components

```
phone browser --HTTPS--> reverse proxy (TLS) --HTTP--> gunicorn (2 workers x 4 threads, gthread)
                                                         Flask app "parchi"
                                                           before_request: session, access, CSRF
                                                           route modules -> store.py -> SQLite
                                                                         -> files.py -> uploads/
operator / cron --> flask --app parchi init | backup | reset-owner | report
```

One host, one `DATA_DIR`:

```
DATA_DIR/parchi.db (+ -wal, -shm)
DATA_DIR/uploads/<family_id>/<32 hex>.<pdf|jpg|png>    files are never overwritten
DATA_DIR/tmp/                                          uploads and exports in progress
DATA_DIR/backups/
```

## 3. Data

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

CREATE TABLE persons (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  birth_year INTEGER,
  blood_group TEXT CHECK (blood_group IN ('A+','A-','B+','B-','AB+','AB-','O+','O-')),
  allergies TEXT, conditions TEXT,
  emergency_name TEXT, emergency_phone TEXT,
  agreed_at INTEGER NOT NULL,                   -- "is an adult and agreed" was ticked
  agreed_recorded_by TEXT NOT NULL,             -- display name of who ticked it
  agreed_version TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  UNIQUE (id, family_id)
);
CREATE INDEX persons_family ON persons(family_id);

CREATE TABLE visits (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family_id INTEGER NOT NULL,
  person_id INTEGER NOT NULL,
  doctor TEXT NOT NULL, specialty TEXT, place TEXT,
  visit_date TEXT NOT NULL, visit_time TEXT,
  reason TEXT, tell_doctor TEXT,
  status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned','completed')),
  doctor_said TEXT,
  completed_at INTEGER,
  wrap_rev INTEGER NOT NULL DEFAULT 0,          -- +1 on every wrap-up save
  created_at INTEGER NOT NULL,
  UNIQUE (id, family_id),
  CHECK ((status = 'completed') = (completed_at IS NOT NULL)),
  FOREIGN KEY (person_id, family_id) REFERENCES persons(id, family_id) ON DELETE CASCADE
);
CREATE INDEX visits_person ON visits(person_id, status, visit_date);
CREATE INDEX visits_family ON visits(family_id, status, visit_date);

CREATE TABLE medicines (                        -- current state
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family_id INTEGER NOT NULL,
  person_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  strength TEXT, pattern TEXT,
  units_milli INTEGER CHECK (units_milli > 0),  -- per day; NULL = as needed / unknown
  purpose TEXT, prescriber TEXT,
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
  visit_id INTEGER,                             -- set when recorded in a wrap-up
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
  kind TEXT NOT NULL CHECK (kind IN ('blood','scan','heart','prescription','discharge','other')),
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

## 4. Routes

Paths sit under the optional URL prefix. "User" = any logged-in member. Every id is looked up inside the caller's
family. POST success answers 303 unless noted. Common errors, not repeated below: logged out → 303 to `/login?next=…`
for **every** non-public path, known or not; bad CSRF → 400; invalid fields → 400 with the form refilled; unknown or
another family's id → 404; member on an owner route → 403.

| Method | Path | Who | Purpose | Specific errors |
|---|---|---|---|---|
| GET | `/healthz` | public | 200 `{"status":"ok"}` after `SELECT 1` and a writable `DATA_DIR` | 503 |
| GET | `/static/...` | public | CSS, JS, icons | |
| GET | `/welcome` | public | Landing page. `/` when logged out redirects here, the only exception to the login redirect | |
| GET | `/sample` | public | Sample brief | |
| GET | `/privacy` | public | Consent and privacy text, operator contact | |
| GET, POST | `/signup` | public | Create family and owner; `?code=` prefills the code. POST shows the recovery code once (200) with a link to `/start` | 400 bad code or name taken; 429 |
| GET, POST | `/login` | public | Log in | 400 same message for unknown name and wrong password; 429 |
| POST | `/logout` | user | Delete this session | |
| GET, POST | `/recover` | public | Login name, recovery code, new password; shows a new code once (200) | 400 generic; 429 |
| GET, POST | `/join/<token>` | public | Accept an invite: name, login name, password, consent | 410 used, expired or unknown; a logged-in caller is told to log out first |
| GET | `/goodbye` | public | Shown after family deletion | |
| GET | `/` | user | Home (5.10) | |
| GET, POST | `/start` | user | "I have a visit soon" (5.5) | 303 Home if the family already has a person |
| GET, POST | `/people/new` | user | Add person, with the "adult, and agreed" tick | 409 plan limit |
| GET | `/people/<id>` | user | Overview: details, current medicines, open questions, visits, reports, follow-ups | |
| GET, POST | `/people/<id>/edit` | user | Edit person | |
| GET, POST | `/people/<id>/delete` | owner | Confirm by typing the person's name; removes records and files | |
| GET | `/people/<id>/medicines` | user | Current, stopped, and full history including void | |
| GET, POST | `/people/<id>/medicines/new` | user | Add; `?from=<medicine id>` prefills to start a stopped one again | |
| GET | `/medicines/<id>` | user | One medicine, its history and run-out date | |
| GET, POST | `/medicines/<id>/change` | user | New strength, pattern or units, with date and reason | 409 stale form or not current |
| GET, POST | `/medicines/<id>/stop` | user | Stop with date and reason | 409 stale form or not current |
| GET, POST | `/medicines/<id>/correct` | user | Fix a typing mistake; not a treatment change | 409 stale form or void |
| POST | `/medicines/<id>/undo-stop` | user | Stopped by mistake | 409 not stopped |
| POST | `/medicines/<id>/void` | user | Entered by mistake; kept in history, hidden elsewhere | |
| POST | `/medicines/<id>/stock` | user | Set count and count date (default today) | 409 not current |
| GET | `/people/<id>/reports` | user | List | |
| GET, POST | `/people/<id>/reports/new` | user | Upload; `?visit=<id>` links it to a visit | 400 type or size; 409 storage limit; 413; 507 disk nearly full |
| GET, POST | `/reports/<id>/edit` | user | Title, date, type | |
| GET | `/reports/<id>/file` | user | View inline; `?download=1` downloads | 404 also if the file is missing (logged) |
| POST | `/reports/<id>/delete` | user | Delete record and file | |
| POST | `/people/<id>/questions` | user | Add question | |
| POST | `/questions/<id>/edit` | user | Edit the text; also the answer, once answered | |
| POST | `/questions/<id>/delete` | user | Delete an open question | 409 answered |
| GET | `/people/<id>/visits` | user | List, newest first | |
| GET, POST | `/people/<id>/visits/new` | user | Plan a visit, including chosen reports | |
| GET | `/visits/<id>` | user | Before or after view by status; when completed, includes the wrap-up as text | |
| GET, POST | `/visits/<id>/edit` | user | Details and chosen reports | |
| POST | `/visits/<id>/delete` | user | Cancel a planned visit | 409 completed, or records are linked to it |
| GET | `/visits/<id>/brief` | user | The brief, with its text version | 303 to the visit if completed |
| GET, POST | `/visits/<id>/wrap-up` | user | Wrap up, or add details to a completed visit (5.6) | 400 visit date in the future; 409 stale form |
| POST | `/visits/<id>/reopen` | user | Back to planned; keeps everything recorded | 409 not completed |
| GET | `/visits/<id>/calendar.ics` | user | Calendar file (5.7) | |
| POST | `/people/<id>/follow-ups` | user | Add follow-up | |
| GET, POST | `/follow-ups/<id>/edit` | user | Edit | |
| POST | `/follow-ups/<id>/done`, `/undone`, `/delete` | user | Mark or remove; `done` is idempotent | |
| GET | `/follow-ups/<id>/calendar.ics` | user | Calendar file | |
| GET | `/family` | user | Members, plan use, export link; owner also sees invites and actions | |
| POST | `/family/rename` | owner | Rename | |
| POST | `/family/invites` | owner | Create; shows the link once (200) | |
| POST | `/family/invites/<id>/delete` | owner | Withdraw an unused invite | |
| POST | `/family/members/<id>/remove` | owner | Remove member | 409 target is the owner |
| POST | `/family/members/<id>/reset-password` | owner | Shows a temporary password once (200) | 409 target is the owner |
| GET | `/family/export` | user | ZIP download | |
| GET, POST | `/family/delete` | owner | Family name and password to confirm | 400; 429 |
| GET, POST | `/account` | user | Display name | |
| GET, POST | `/account/password` | user | Current and new password; ends the user's other sessions | 400; 429 |
| POST | `/account/recovery-code` | owner | Password; shows a new code once (200) | 400; 429 |

## 5. Algorithms

### 5.1 Medicine history

`medicines` holds the present; `medicine_events` records how it got there. Only `medicines.py` writes either,
always both in one transaction.

- **started:** `event_date = start_date`. Blank means "long-standing or not known": the brief says the start date is
  not recorded and never lists it as a change.
- **changed:** strength, pattern or units must differ, else 400.
- **stopped:** the reason is prompted, not required. To restart, add the medicine again.
- **corrected, stop_undone, voided:** dated today. Name, purpose, prescriber and start date change only by `correct`.
- **Dates:** a change or stop is ≤ today and ≥ the start date and the latest remaining change or stop.
  A corrected start date is ≤ today and ≤ the first later change.
- **Stale forms:** change, stop and correct forms carry the medicine's latest event id; if it has moved on, answer 409
  with the present values, so relatives cannot overwrite each other unnoticed.
- **Pattern and units:** if the pattern is 3 or 4 numbers joined by `-` (`1-0-1`, `0.5-0-0.5-0`), units per day equal their
  sum: blank is filled in, a mismatch is a 400. Any other pattern is free text.
- **Stock on a change:** new strength clears the stock (old tablets no longer match). If only units changed and
  `stock_date ≤ change date`, set stock to `max(0, stock − old_units × days between)` and `stock_date` to the change
  date. A correction leaves stock alone.

### 5.2 Changes since the last completed visit

`V` = the person's completed visit with the greatest `(visit_date, visit_time or '00:00', id)`, with any doctor.
If there is none, the brief says there is no earlier visit (A4).

`timeline(person)` walks each non-void medicine's events by `id`:

```
started      append Started(date = medicines.start_date, to = values);          cur = values
changed      append Changed(date, reason, from = cur, to = values);             cur = values
corrected    cur = values; set .to of the latest Started/Changed entry = values
stopped      append Stopped(date, reason, from = cur)
stop_undone  drop the latest Stopped entry
```

It drops any Changed whose `from` and `to` have equal strength, pattern and units. The brief keeps an entry when:

1. its event has `visit_id = V.id`; or
2. its date is after `V.visit_date`; or
3. its date equals `V.visit_date` and the event's `created_at` ≥ the earlier of V's start instant (no time = 00:00)
   and `V.completed_at`.

Undated entries fail 2 and 3. List every kept entry, not the net effect. Rule 1 is deliberate: a change made at
the cardiologist's is news to the next, different doctor.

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

- person: name, age as "about N" (this year − birth year), birth year, blood group, emergency contact;
- allergies and conditions; blank reads "none recorded", never "none";
- visit: doctor, specialty, place, date, time, reason, `tell_doctor`;
- changes: state `no_earlier_visit`, `no_changes` or `list`, with V's date and doctor;
- current medicines: name, strength, pattern, units per day, purpose, prescriber, start date, and "changed" or
  "started" if in the list above;
- all open questions, oldest first; chosen reports (date, title, type); prepared date and time.

The text carries the same facts, with `*bold*` headings. It sits in a read-only textarea; a button copies it, or selects
it if copying is unavailable. No `wa.me` link: that puts health data in a URL. Nothing is ever cut to fit; an unusually
long brief runs to a second page. The footer links to `/sample`.

**Sample:** `/sample` renders the same template from a fixed fictional dict in `sample.py`, dated relative to today, marked as
an example. It never touches the database. `/welcome` and `/sample` pass a well-formed `?code=` on to their sign-up links.

### 5.5 "I have a visit soon"

`/start` is one form: parent's name, the "adult, and agreed" tick, visit date (time optional), doctor, medicine rows (name,
strength, pattern), one question. Name, tick, date and doctor are required. One transaction checks that the family has no
person, inserts everything (start dates blank), then goes to the brief. That check also makes a double tap harmless.

### 5.6 Wrap-up

One multipart form that works without JS: `doctor_said`; a prescription photo; an answer box per open question; per current
medicine an action (`none`, `change`, `stop`) with fields, date (default: visit date) and event id; new-medicine rows;
follow-up rows (default owner: me); a next visit, prefilled with this doctor, created only if dated. Three
blank rows of each kind are shown, JS adds more, the server reads up to 20. Blank rows are ignored; partly filled ones are
validated. Allowed from the visit's local date on. At least one thing must be entered or already linked; a photo alone is enough (A15).

On a completed visit the same form, with `doctor_said` filled in, adds details later. Further photos go through `reports/new?visit=`.

1. Check `wrap_rev`, then the photo (section 7). **If the photo is valid, save it first in its own transaction**: type `prescription`, the
   visit's date, linked to the visit. If other fields then fail, the photo is safe and the page says so; a phone
   cannot refill a file field and the slip may be gone. A refused photo saves nothing and keeps the typed text.
2. Validate everything else; report all errors together with every value kept.
3. In **one** transaction:
   - `UPDATE visits SET status='completed', completed_at=COALESCE(completed_at, now), doctor_said, wrap_rev=wrap_rev+1 WHERE id AND
     family_id AND wrap_rev=<form value>`; zero rows → 409 (double submit, or a relative was first), keeping the typed text on screen;
   - save non-blank answers to questions still open; others stay open;
   - apply medicine changes, stops and additions through `medicines.py` with this `visit_id`; a new medicine's prescriber defaults to this doctor;
   - insert follow-ups, then the next visit.

Medicines and questions must belong to the visit's person, else 404.

`build_summary(store, visit)` and `summary_text(dict)` give the wrap-up as text (A16): person, doctor, date, what the doctor said,
answers, `timeline` entries with this `visit_id`, linked follow-ups with owner and date, the person's next planned visit with its doctor.

### 5.7 Calendar files

`calendar.py` builds one `VEVENT` by hand: CRLF, `\ ; ,` and newlines escaped, lines folded at 75 octets without splitting a character.
`UID` is `visit-<id>@<host>` or `followup-<id>@<host>`, so importing again updates. A timed visit is converted to UTC and lasts an
hour; without a time, and for follow-ups, it is an all-day event. Visit: doctor, person, place. Follow-up: task, person, owner. Never the
reason, notes or medicines, because calendars sync elsewhere. No alarms.

### 5.8 Family isolation

The one place is `FamilyStore(conn, family_id)` in `store.py`, created by `before_request` as `g.store` from the session's
user. `family_id` never comes from a URL or form.

- `get(table, id)`: `WHERE id=? AND family_id=?`, or 404.
- `insert` sets `family_id` itself; `update` and `delete` add `AND family_id=?` and give 404 on zero rows.
- `query(sql, params)` binds `:fid` and raises if `:fid` is not in the SQL.

Table and column names come from code constants. Raw connections are used only in `db.py`, `store.py`, `auth.py` and
`cli.py`; everything else uses `g.store`, and a test scans the source for exceptions. Behind it, the composite foreign keys make a cross-family
link impossible. Related records named in a form must also match the person.

### 5.9 Accounts

- **Login name:** lower-cased, `[a-z0-9._-]{3,30}`, unique across the service. **Password:** 10-128 characters, not the login name.
- **Session:** 32 random bytes in the cookie, SHA-256 in the table. Each request joins `sessions` to `users`, so deleting
  either row ends access on the next request. Ends after 30 idle days or 90 days in total; `last_seen_at` is written at most hourly.
- **Removing a member** deletes the user row; sessions cascade. Records keep the display name as text.
- **Reset by owner:** random 12-character password, `must_change_password=1`, that user's sessions deleted. While the flag is set,
  every page redirects to `/account/password`, except logout and static files.
- **Recovery code:** 20 random characters from `23456789ABCDEFGHJKMNPQRSTVWXYZ`, in groups of 4; spaces, dashes and case are ignored; stored as
  SHA-256. Using it sets the password, ends all sessions, replaces the code and logs in. If both are lost,
  `reset-owner <login>` prints a new code; the README says to check who is asking.
- **Sign-up codes:** `SIGNUP_CODES` pairs reusable codes with channel labels. The server compares in constant time, ignoring case, and stores
  the label in `families.channel`. With `OPEN_SIGNUP=0` a valid code is required, and an empty list means nobody can sign up. With open
  sign-up the code is optional and an unknown one counts as `none`, so an old printed card never blocks anyone.
- **Invites:** 32 random bytes in a link built from `PUBLIC_URL`, SHA-256 stored, valid while `now < created_at + 604800`. In one transaction:
  `UPDATE invites SET used_at WHERE token_hash AND used_at IS NULL AND expires_at > now`; if one row changed, insert the member. If the login name is taken, roll back, so the link still works.

### 5.10 Home, limits, counts

- **Home:** planned visits from today on; earlier planned visits as "needs wrap-up"; undone follow-ups that are overdue (`due_date < today`)
  or due by today + 7, with person and owner; medicines with `run_out ≤ today + 7`, including dates already past.
- **Plans:** `PLANS_JSON` maps a plan to `people` and `storage_mb` and must contain `free`; a family's unknown plan falls back to it with a
  logged warning. Limits are checked inside the inserting transaction: number of persons, and `SUM(size_bytes)` + new file. Lowering a limit never hides data.
- **Counts:** set once, in `families`: `first_brief_at` with its visit id, when a brief is shown (not the sample); `second_visit_brief_at`, when a
  *different* visit's brief is shown; `first_wrapup_at`; `second_member_at`, when a join makes two users. This stamp is the only data a GET writes besides session upkeep.
- **`report [--signed-up-before DATE]`** prints one row per channel: families, first brief, first wrap-up, second member, second visit's
  brief within 90 days **of sign-up**. The option leaves out families too new for the 90 days. Deleted families are not counted, and the output says so.

### 5.11 Export and deletion

- **Export:** in one read transaction, write a ZIP to `tmp/`, open it, unlink it, stream it. It holds `data.json` (every row of
  `families`, `users` and each table with a `family_id`), the same as `csv/<table>.csv` (UTF-8 with BOM; cells starting with `= + - @` or tab get a
  leading `'`), and `reports/<person>-<id>/<date>-<title>-<id>.<ext>`, with `/ \ : * ? " < > |` and control characters replaced and names cut to 60 characters.
  Left out: hashes, sessions, invites. A missing file is named in `MISSING.txt` and logged.
- **Family deletion:** the page offers the export first. After name and password, `DELETE FROM families` cascades; then remove `uploads/<family_id>`, run
  `wal_checkpoint(TRUNCATE)`, clear the cookie, go to `/goodbye`. `init` retries leftover files.
- **Person or report deletion:** commit the database first, then unlink the files.

**What remains after a family is deleted** (the privacy page must state it):

| What | Contains | Until |
|---|---|---|
| Backups, here and copied elsewhere | Everything, as of the backup | `BACKUP_DAYS` plus one day, if the nightly job and the same limit on copies are kept |
| Request logs | Time, IP address, user and family numbers, route pattern, status | 180 days (operator's log setting) |
| Throttle records | Hashed keys | One day after the last attempt, at the next backup or `init` |
| Files relatives downloaded, printed or shared | Whatever they took | Outside our control |

After a restore the operator must delete again any family deleted since that backup; the logs show the family number
(`POST /family/delete`, 303). The 2027 rules may require keeping some data for longer: that needs legal advice before strangers sign up, and may change this table.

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
   and type are ignored. Inputs use `accept="image/jpeg,image/png,application/pdf"`, which makes iPhones send JPEG rather than HEIC.
4. 507 if free disk would fall under `MIN_FREE_MB`.
5. fsync, move to `uploads/<family_id>/<32 hex>.<ext>`, then insert the row with the limit check. On any failure, unlink.

Files are served only through the app after `g.store.get`, with the stored MIME type and a cleaned download name. CSP on images is
`default-src 'none'; frame-ancestors 'none'`; on PDFs only `frame-ancestors 'none'`, because stricter policies break browser PDF viewers.

## 8. Security

| Threat (STRIDE) | Control |
|---|---|
| Spoofing | `scrypt:32768:8:3` through `werkzeug.security`; a dummy hash is checked for unknown names; throttling |
| Tampering | CSRF token on every POST; Jinja autoescape, no `\|safe`; bound SQL parameters |
| Repudiation | `recorded_by`, `uploaded_by`, `done_by`, `agreed_recorded_by`; request log |
| Information disclosure | Default-deny login check; 5.8; `Cache-Control: private, no-store` on all non-static responses; no health data in logs or URLs |
| Denial of service | Throttling, upload cap, plan limits, disk floor |
| Elevation | Role read from the database on each request; one owner-check decorator |

- **Access:** one `before_request` hook; only endpoints in a `PUBLIC` set skip login. `next` must start with a single `/` and hold no
  backslash or control character; otherwise go Home.
- **Cookie:** `parchi_session`, HttpOnly, SameSite=Lax, Secure when `PUBLIC_URL` is https, Path = prefix or `/`.
- **CSRF:** logged in, a hidden field must equal `sessions.csrf_token`. Logged out, it must equal a random `parchi_anon` cookie
  with the same attributes. Constant-time compare.
- **No `SECRET_KEY`:** Flask's signed session is unused.
- **Throttle:** failures in `attempts` under hashed keys, inserted before checking and deleted on success. Name + IP 8 per 15 min, IP 60 per 15 min, name 50 per
  hour, shared by login, recovery and password confirmations. Sign-up 10 posts per IP per hour. Then 429.
- **CSP on pages:** `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'`.
  So no inline script, `style=` or `on…=`.
- **Other headers:** `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`
  (a file input can still open the camera), and HSTS for one year when https.
- **Logs:** one JSON line per request to stderr with the fields in 5.11 plus duration. Never the real path (it may hold an invite token), query, form values, names or
  file titles. For an unhandled error log the exception type and stack locations, **not its message**, which can quote user input. gunicorn's access log is off, and the proxy examples turn theirs off too.
- **At rest:** umask 077, non-root user. SQLite is not encrypted: the README tells the operator to use disk encryption and to encrypt backups before copying them
  off the machine, with one worked example. No code for this.

## 9. Configuration

| Variable | Default | Meaning |
|---|---|---|
| `DATA_DIR` | `./data` (`/data` in Docker) | Database, uploads, backups |
| `PUBLIC_URL` | `http://localhost:8000` | Exact address users open, e.g. `https://example.in/parchi`. Its path is the URL prefix; its scheme sets Secure and HSTS; it builds invite links |
| `PROXY_HOPS` | `0` | Trusted reverse proxies in front (usually 1): `ProxyFix(x_for=N, x_proto=0, x_host=0)`, for the client IP |
| `BIND` | `127.0.0.1:8000` (`0.0.0.0:8000` in Docker) | gunicorn address |
| `WEB_WORKERS` / `WEB_THREADS` | `2` / `4` | gunicorn |
| `APP_TZ` | `Asia/Kolkata` | Service time zone |
| `OPEN_SIGNUP` | `1` | `0` = a code is needed |
| `SIGNUP_CODES` | empty | `CODE:channel,CODE:channel`; codes `[A-Z0-9-]{4,40}`, labels `[a-z0-9-]{1,30}`, `none` reserved |
| `PLANS_JSON` | `{"free":{"people":5,"storage_mb":300}}` | Limits |
| `OPERATOR_NAME`, `OPERATOR_CONTACT` | empty | Grievance contact on `/privacy`; `init` warns when empty |
| `MIN_FREE_MB` | `500` | Disk floor for uploads |
| `BACKUP_DAYS` | `7` | Age at which backups are deleted |

Invalid values stop start-up with a one-line reason. A small WSGI wrapper sets `SCRIPT_NAME` to the prefix and removes it from `PATH_INFO` if
present, so it works whether or not the proxy strips it. All links use `url_for`. With `PROXY_HOPS=0` behind a proxy, all users share one IP and one throttle: the README must say so.

## 10. Operations

- **Start:** `flask --app parchi init && gunicorn -c gunicorn.conf.py 'parchi:create_app()'`, the same in Docker and systemd.
- **`init`:** creates directories (0700), applies migrations, then cleans up: expired sessions, attempts over a day old, expired backups, and upload or `tmp` files over an
  hour old with no database row.
- **Migrations:** `migrations/NNN_name.sql`, applied in order above `PRAGMA user_version`, each in one transaction that also sets the version. An existing database is
  first copied with `VACUUM INTO backups/pre-<version>-<stamp>.db`. Forward only. The app will not start if the version differs from the code's.
- **`backup`** (nightly by cron): writes `backups/parchi-<stamp>/parchi.db` through SQLite's backup API, hard-links the upload files it
  lists into `uploads/`, then does the same clean-up as `init`. Safe while running. Links take almost no space but share the disk, so copy the folder, encrypted, to another machine in India.
- **Restore:** stop the app, set the old `DATA_DIR` aside, **copy** (not move or link) the backup's `parchi.db` and `uploads/` into a new one, run `init`, repeat
  later deletions, start.

## 11. Decisions

| Decision | Instead of | Why, and the cost |
|---|---|---|
| SQLite, one host | Postgres | Nothing to administer; ends at one machine |
| Current row plus append-only events | Version rows only | Simple reads; only `medicines.py` may write |
| `family_id` everywhere, composite keys, one store | Checks in each route | One place to review; slightly wider tables |
| Server-side sessions | Signed cookies | Instant removal; one small read per request |
| `PUBLIC_URL` sets prefix, scheme and links | Trusting proxy headers | One setting, no host-header attacks; it must be right |
| Follow-up owner is a name | Link to a user | Works for relatives without an account and after removal |
| Removed users are deleted | Disabled flag | Less personal data kept; the login name becomes free |
| Prescription photo saved before the rest | One transaction for all | The photo survives a typing error; a visit can hold a photo before it is wrapped up |
| Text in one Python dict | gettext | No build step or tools; no translation workflow |
| Counts as stamps on the family | Event log | No activity trail is kept; deleted families leave the counts |
