-- SmritiCare schema, version 1. The SQL is the frozen schema in docs/architecture.md.
BEGIN IMMEDIATE;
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
PRAGMA user_version = 1;
COMMIT;
