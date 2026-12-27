# Task: MongoDB as the database

Sponsor's decision, 27 Dec 2026: MongoDB on their own server. It is a single server, not a replica set, so there are
no transactions. Branch `feat/vachandesk-mongodb`.

## Design
One MongoDB document per workspace holds all of that workspace's rows. A request loads it into an in-memory SQLite
database that has the existing schema, triggers and view. All existing SQL, guards and money rules run there unchanged.
A write is saved back as one replacement of the document, which MongoDB does all or nothing. SQLite never touches disk.

Collections:
- `workspaces`: `{_id: int, rev: int, schema: int, login_name: str, tables: {name: [row, ...]}, seq: {name: int}, lease: {token, until}}`.
  `tables` has every table except sessions, devices and attempts. Rows are plain objects in rowid order (that order has
  meaning for fresh_links). `seq` is sqlite_sequence. `login_name` is copied from the workspaces row at each save.
  Indexes: unique `login_name`; `tables.items.link_hash`; `tables.fresh_links.link_hash`.
- `sessions`: `_id` = token_hash, workspace_id, csrf_token, flash, created_at, last_seen_at. Index workspace_id.
- `devices`: `_id` = token_hash, workspace_id, created_at. Index workspace_id.
- `throttle`: `{_id: key, hits: [{id, at}], last: int}`.
- `meta`: `{_id: "schema", version}` and `{_id: "workspace_id", value}` (the counter).

`migrations/003_mongo.sql` drops the sessions, devices and attempts tables (user_version 3), so SQL that still
uses them fails loudly.

## Interfaces (frozen), app/db.py
- `mongo(cfg=None)`: the pymongo Database, from config `MONGO_URL` and `MONGO_DB`. One client per process and URL, made on first
  use (after gunicorn forks). `serverSelectionTimeoutMS=5000`, write concern w=1 with journal.
- `load(workspace_id, database=None)`: a `Memory` for that workspace, or None. `Memory.conn` is the sqlite3 connection, with
  attributes `workspace_id`, `rev`. `Memory.fill(doc)` refills the SAME connection: `conn.deserialize()` of a cached template
  without triggers, insert the rows and sqlite_sequence, then create the triggers. Foreign keys and recursive triggers on.
  The template and the trigger list are built once per process from the migration files.
- Outside `tx` the connection has `PRAGMA query_only=ON`, so a forgotten write fails.
- `open(workspace_id)`: the connection for this request, kept in `g`. 404 is the caller's job: returns None if missing.
- `get()`: the connection opened by `open()`; RuntimeError if there is none.
- `tx(workspace_id=None, database=None)`: context manager that yields a connection. Without an id: the request's workspace, on
  the same connection object as `get()`. With an id: the request's connection if it is that workspace, else a
  temporary one. Steps: take the lease; refill if `rev` changed; query_only off; BEGIN; body; then, if rows changed, save with
  a filter on `_id`, `rev` and `lease.token`, `rev` + 1 and the lease removed; COMMIT in memory after the save. Any
  exception: ROLLBACK, release the lease, re-raise. Exactly one document must match the save, else raise `Busy` and mark
  the memory stale so the next use reloads. If the body deleted the workspaces row: delete its sessions and devices, then
  delete the document with the same filter.
- Lease: `find_one_and_update` that succeeds when there is no lease or `until` is past, compared on MongoDB's own clock
  (`$$NOW`), 15 seconds long. Others retry about every 25 ms for 5 seconds, then `Busy`. A missing workspace raises `Missing`.
- `create_workspace(values)`: the new id, or None when the login name is taken. Id from the counter. `seq` for clients,
  projects, items, questions and billings starts at id * 1_000_000, so ids stay unique across workspaces.
- `by_login(login_name)`: `{id, password_hash, recovery_hash}` or None. `by_link(link_hash)`: `(item_id, workspace_id)` or None.
- `each_workspace(database=None)`: yields ids. `healthy()`: MongoDB answers and the schema version matches.
- `latest_version()`, `migrations()`, `version(database=None)` (0 when empty), `migrate(cfg)`: makes the indexes, then upgrades each
  document whose `schema` is older by filling a memory database of its old version, running the later files and saving.
  SystemExit "database is newer than this version of the app" as today. A backup is written first if documents will change.
- `hold(workspace_id, database=None)`: context manager that only takes and releases the lease.

## The rest
- auth.py: sessions and devices straight in MongoDB. Anything that ends sessions because of a password or code change happens
  inside `tx(workspace_id)`, and the sessions are deleted BEFORE the save, so a crash can sign people out but
  never leave an old session alive. `start_session` checks the stored hash and inserts the session inside `tx(workspace_id)`.
  The device limit per workspace stays.
- throttle: same limits, windows and answers. Each key is one atomic update (pipeline: drop hits outside the window, add one only
  if there is room). If a later key is full, take back what the earlier keys added, then 429. Returns what `forget` needs.
- `forget`, `login_attempt` and the others keep their meaning. Unknown login names still cost a password hash.
- cli.py: `init`, `backup`, `after-restore`, `reset-owner`, `report` keep their words and results. `backup` writes
  `backups/<stamp>.jsonl.gz` (bson.json_util, one line per workspace document without its lease, first line with the schema version,
  last line with the counter; no sessions). New `restore FILE`: only into an empty database, else a clear refusal. Cleanup removes
  old sessions, devices, throttle documents and backups as now.
- config: `MONGO_URL` (default mongodb://127.0.0.1:27017) and `MONGO_DB` (default vachandesk). MONGO_URL is never logged or shown.
- store.py: remove sessions from TABLES; `checkpoint` goes away together with its call. links, client, settings, public, `__init__`,
  gunicorn.conf.py, deploy/env.example, README and docs/architecture.md (database section) follow.
- requirements.txt: `pymongo==4.20.3` and its dependency `dnspython`.

## Must stay true
Every rule in the tests. Client pages: GET and HEAD write nothing. One workspace can never read another's rows. No new
SQL string building from user input. Nothing is written outside `tx` except sessions, devices and throttle.

## Tests
A real MongoDB at `TEST_MONGO_URL` (default mongodb://127.0.0.1:27117); a clear failure if there is none. Each app gets its own
database name, dropped afterwards.
