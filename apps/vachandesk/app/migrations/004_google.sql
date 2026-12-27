BEGIN;
ALTER TABLE workspaces RENAME COLUMN login_name TO google_sub;
ALTER TABLE workspaces DROP COLUMN password_hash;
ALTER TABLE workspaces DROP COLUMN recovery_hash;
ALTER TABLE workspaces ADD COLUMN email TEXT;
ALTER TABLE workspaces ADD COLUMN owner_name TEXT;
PRAGMA user_version = 4;
COMMIT;
