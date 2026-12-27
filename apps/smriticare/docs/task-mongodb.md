# Task: MongoDB as the database

Sponsor's decision, 27 Dec 2026: MongoDB on their own server. It is a single server, so there are no transactions.
Branch `feat/smriticare-mongodb`. VachanDesk already works this way; its tested `db.py` is the model.

## Design
One MongoDB document per family holds all of that family's rows. A request loads it into an in-memory SQLite database with
the existing schema, so all SQL and checks stay as they are. A write is saved back as one replacement of the document, all
or nothing, under a short lease. SQLite never touches disk. Photos and reports stay files on disk.

Collections:
- `families`: `{_id: int, rev, schema, tables: {name: [row, ...]}, seq: {name: int}, lease: {token, until}}`. `tables` has every table except
  sessions, attempts and ai_months; rows in rowid order. Indexes: unique `tables.users.login_name`; unique `tables.invites.token_hash`
  (partial: only where that field exists, so families without invites do not collide).
- `sessions`: `_id` = token_hash, user_id, family_id, csrf_token, flash, created_at, last_seen_at. Indexes user_id, family_id.
- `throttle`: `{_id: key, hits: [{id, at}], last}`. `ai_months`: `{_id: month, reads}`.
- `meta`: `{_id: "schema", version}` and `{_id: "family_id", value}`.

`migrations/004_mongo.sql` drops sessions, attempts and ai_months (user_version 4), so SQL that still uses them fails loudly.

## Interfaces (frozen), smriticare/db.py
As in VachanDesk with family for workspace: `mongo(cfg=None)`, `load(family_id, database=None)`, `Memory`, `open(family_id)`, `get()`, `close()`,
`tx(family_id=None, database=None, write=True)`, `hold(family_id, database=None)`, `Busy`, `Missing`, `create_family(family_values, owner_values)` (family
and owner in one save; new `(family_id, user_id)`, or None when the login name is taken), `by_login(login_name)` (family_id and the user row, or None),
`by_invite(token_hash)` (family id or None), `each_family(database=None)`, `healthy()`, `latest_version()`, `migrations()`, `version(database=None)`, `migrate(cfg)`,
`ensure_indexes(database)`, `make_dirs(data_dir)`.
- Outside `tx` the connection is `query_only`. Ids of every AUTOINCREMENT table except families start at family id * 1_000_000.
- A login name taken by another family while joining shows as DuplicateKeyError at the save: give the same answer as today.
- `FamilyStore.tx` uses `db.tx(self.family_id)`; the store always uses the live connection.
- Deleting a family deletes its sessions, then the document, then its files as today.

## The rest
- auth.py: the session row plus the user row of the family in memory give the same `g.user` and `g.session` as today. A session whose user is
  gone is dead. Sessions that must end (password change, removal, reset, recovery) are deleted inside the tx BEFORE the save.
- throttle: each key one atomic update; when a later key is full, take back the earlier ones. Same limits and answers.
- ai_months: one atomic update that adds a read only below the limit. In `reserve_read` count the month last; give it back when the save fails.
  `release_read` gives back both counts. A month never goes below zero.
- cli.py: every command keeps its words and results. `backup` keeps its folder with the uploads; the database part becomes
  `families.jsonl.gz` (first line schema version, last line the counter, no sessions). New `restore FOLDER_OR_FILE`: only when there are no
  families; else a clear refusal. Afterwards the restore steps in the README are followed as today.
- config: `MONGO_URL` (default mongodb://127.0.0.1:27017), `MONGO_DB` (default: the product name in lower case, from where the name is
  already kept in code). MONGO_URL is never logged or shown.
- requirements.txt: `pymongo==4.20.3`, `dnspython==2.9.2`. deploy/env.example, README and docs/architecture.md (database section) follow.

## Must stay true
Every rule in the tests. One family can never read another's rows. GET pages write nothing they do not write today. Nothing is
written outside `tx` except sessions, throttle and ai_months.

## Tests
A real MongoDB at `TEST_MONGO_URL` (default mongodb://127.0.0.1:27117), a clear failure without it; one database per app data folder, dropped after.
