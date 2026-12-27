-- SmritiCare schema, version 5: Google login replaces passwords and recovery codes.
BEGIN IMMEDIATE;
CREATE TABLE users_new (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
  google_sub TEXT NOT NULL UNIQUE,
  display_name TEXT NOT NULL,
  email TEXT,
  role TEXT NOT NULL CHECK (role IN ('owner','member')),
  consent_version TEXT NOT NULL,
  consented_at INTEGER NOT NULL,
  created_at INTEGER NOT NULL
);
INSERT INTO users_new (id, family_id, google_sub, display_name, email, role, consent_version, consented_at, created_at)
  SELECT id, family_id, login_name, display_name, NULL, role, consent_version, consented_at, created_at FROM users;
DROP TABLE users;
ALTER TABLE users_new RENAME TO users;
CREATE UNIQUE INDEX one_owner ON users(family_id) WHERE role = 'owner';
CREATE INDEX users_family ON users(family_id);
PRAGMA user_version = 5;
COMMIT;
