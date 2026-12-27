---
name: release-web-app
description: Use when setting up CI, choosing where an app runs, preparing or doing a release, or recovering from a bad one. Covers small self-hosted Python web apps on one server with nginx, containers or systemd, backups that restore, headers, monitoring and rollback.
---

# Release a web app

A release is ready when a tired person could undo it at midnight by following the page.

**Nothing goes live without the sponsor's yes, recorded with date and version.**

1. **CI on every pull request:** clean install from the lock, lint, all tests split to run together, dependency audit, image build and start-up check, with a health request. Actions pinned to a commit, `permissions: contents: read`.
   A red check is explained, never bypassed.
2. **Configuration** from the environment, listed in `.env.example` without values. The app refuses to start with a missing or default secret.
3. **Process:** not root, read-only filesystem except data, memory limit, restart policy, health endpoint that touches the database and says nothing private.
4. **In front:** TLS, HTTP to HTTPS, HSTS once HTTPS is proven, body size limit matching the app's, real client address passed by one trusted proxy only, long cache for versioned static files, none for private pages.
5. **Data:** consistent copy (`sqlite3 .backup`, not `cp`), encrypted, off the server, kept 7 daily and 4 weekly. **Restore it to an empty machine and count rows** before the first release and every quarter after. An untested backup does not exist.
6. **Migration:** backup, migrate, check, open. Say whether the old version can read the new data. If not, rollback means restore, so say how much would be lost.
7. **After:** smoke test the main story on the live address, check headers and certificate, watch errors for an hour.
8. **Told when it breaks:** uptime check from outside, disk space, failed backup, certificate expiry. Each goes to a person.

**Rollback page:** the exact commands, how long they take, who decides. Practise it once.

Then run `docs/release-checklist.md` and record every line as pass, fail or accepted with a reason.
