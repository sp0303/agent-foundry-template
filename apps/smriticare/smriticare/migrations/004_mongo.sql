-- SmritiCare schema, version 4: sessions, attempts and ai_months now live in MongoDB.
BEGIN IMMEDIATE;
DROP TABLE IF EXISTS sessions;
DROP TABLE IF EXISTS attempts;
DROP TABLE IF EXISTS ai_months;
PRAGMA user_version = 4;
COMMIT;
