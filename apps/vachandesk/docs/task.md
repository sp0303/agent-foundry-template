# T-002: build the VachanDesk core

| Field | Value |
|---|---|
| Objective | Build PRD "Must have" 1-13 with K1-K15 ([prd.md](prd.md)), as designed in [architecture.md](architecture.md) and `../design/spec.md`, ready to run on one Linux server |
| Not in this task | The PRD's Stage 2 |
| Branch | `feat/vachandesk-extra-work-approvals`, one PR |
| Assignee | Developer (Claude agent) |
| `context_refs` | The three documents above, `../design/tokens.css`, `../design/client-page-mockup.html` |
| `allowed_paths` | `apps/vachandesk/**` |
| `interfaces_frozen` | In `architecture.md`: the SQL schema with triggers, route table, configuration names. Also `docs/prd.md` and `design/**` |
| Stack | Python 3.11+, Flask, Jinja2, stdlib `sqlite3`, gunicorn, pytest. Plain JS and CSS, no build step, no CDN |
| Budget | One PR; no dependencies beyond the stack |

**When documents disagree:** the PRD wins on scope, `architecture.md` on routes, data and behaviour, `design/spec.md` on look, page order and wording.
If something is still open, take the simplest reading, record it in the PR under "Assumptions", and carry on; for this task that replaces the
"stop and ask" rule in `AGENTS.md`. If a frozen item cannot work as written, make the smallest change that does and list it first in the PR.

Share no code with other apps in this repository.

## Layout

```
apps/vachandesk/
  README.md  Dockerfile  .dockerignore  .gitignore  gunicorn.conf.py
  requirements.txt        flask, gunicorn and their transitive packages, all ==
  requirements-dev.txt    -r requirements.txt, pytest, pytest-cov, all ==
  deploy/                 systemd service, nginx and Caddy examples, env.example
  app/
    __init__.py  create_app(config=None), hooks, headers, error pages, prefix wrapper
    brand.py     NAME
    config.py  clock.py  db.py  store.py  forms.py (parsing, limits)
    money.py     parse and format paise
    tally.py     counted items, totals, goodwill, delivery, unbilled
    items.py     state machine, view_state: the only writer of items, approvals, billings
    offer.py     build_offer, canonical JSON, fingerprint
    links.py     key, token, lookup by hash
    messages.py  WhatsApp and email texts and links
    auth.py      sessions, CSRF, throttle, sign-up, login, recover, password
    client.py    /c/ routes
    public.py  home.py  clients.py  projects.py  extras.py  settings.py
    export.py    CSV writer, ZIP
    cli.py       init, backup, reset-owner, report
    text/        __init__.py (t), en.py
    migrations/001_init.sql
    templates/  static/
  tests/
```

Flat modules; no service layer, form library or base classes beyond these.

## Acceptance

Tests go through HTTP with Flask's test client and a temporary `DATA_DIR`, unless noted. Given/When/Then is in the PRD.

| | Test file | Must also cover |
|---|---|---|
| K1 | `test_tally.py` | Same figure on client page, Home, project page and statement |
| K2 | `test_versions.py` | Edit answers 409; old link: updating, then replaced with a working link to the new one; draft deleted → withdrawn; approve on the old one refused in each case |
| K3 | `test_record.py` | Two threads approving at once give one row; second name ignored; every POST route tried on an approved item leaves its wording and record byte-identical. Direct SQL `UPDATE` of wording, and `DELETE` or `INSERT OR REPLACE`, on approved items and approvals raises |
| K4 | `test_expiry.py` | 23:59:59 accepted, 00:00:00 refused, by the fake server clock; Home and client page agree |
| K5 | `test_tally.py` | Value 0; no-charge items are not in the unbilled list |
| K6 | `test_tally.py` | Month and leap-year ends; no delivery date; second approver sees 15 July, first link keeps its own figures |
| K7 | `test_isolation.py` | Two workspaces with every record type. Loops over `app.url_map`: every route with an id gives 404 for the other workspace, whose rows are unchanged. Foreign ids in forms and queries. Client page holds no other item's title. Source scan for raw connections |
| K8 | `test_client_page.py` | GET and HEAD on `/c/` in every state, with a WhatsApp user agent and with an owner's cookie: database content identical before and after |
| K9 | `test_questions.py` | Reply after closing refused; reply cannot change; duplicate post ignored; caps |
| K10 | `test_accounts.py` | Missing, wrong and empty-list codes leave no rows; a valid code stores its channel |
| K11 | `test_pages.py` + manual | At most 4 visible required fields on `/extras/new`; no inline script or style anywhere |
| K12 | `test_money.py` | ₹0.01, ₹999, ₹1,000, ₹1,25,000, ₹4,000.50, the maximum; three decimals, minus, letters refused |
| K13 | `test_operations.py` | New app on the same `DATA_DIR`; `init` twice; backup then restore; workspace deletion passes the triggers, leaves no rows, and its links give 404; the other workspace is untouched |
| K14 | `test_noted.py` | Words on Home, project page, item page, statement, CSV, and the line on another extra's client page; no stamp; direct SQL to `approved` raises; confirm: waiting counts once, yes counts once, no stops counting; billed carries over |
| K15 | `test_export.py` | All four characters, tab, leading spaces, in the unbilled CSV and the export |

Also test:

- approve with stale `shown` (other extra approved, reply added, project price edited) → 409, nothing stored; the resubmitted page is accepted and `shown_json` matches it;
- approve against withdraw and against revise, in both orders and with threads;
- `/c/` POST: cross-site `Sec-Fetch-Site` and signed-in sender get 403; works with no cookies at all;
- a draft without a price saves, shows, and cannot be sent;
- a link shown again equals the first; a lost key keeps old links working; no token in the database, backup or logs;
- `wa.me` and `mailto` links with `&`, `#`, `+`, `%`, newline, emoji and Hindi decode to the exact text;
- project lock, GST label change, `form_key` double submit, plan limits;
- login redirect over `app.url_map`; missing or wrong CSRF token on every other POST route; throttle limits; `next`; headers; URL prefix with and without stripping; session ends at 30 and 90 days;
- report for two channels on days 20, 21, 27 and 28, with no name or amount in it;
- no submitted value in logs, also after a forced error; no literal words in templates outside `t()`; the product name in `app/` only in `brand.py`.

The `url_map` loops must fail when a new route is not covered; no silent skips.

## Definition of done

- [ ] All tests pass on Python 3.11; coverage of `app/` is at least 85%.
- [ ] Sign-up, fast path, approve, decline and ask work with JavaScript off and by keyboard.
- [ ] Manual, in a real browser at 360 px: every screen and client state, no sideways scroll; the statement prints cleanly on A4. The PR says how, with made-up data only.
- [ ] Runs without Docker by following the README in a clean virtual environment. The Docker image builds, runs as non-root with a volume on `/data`, and passes `/healthz`. If Docker is unavailable, say so.
- [ ] README: run locally, deploy both ways, every setting, HTTPS proxy, 6-hourly backup, separate copy of `link.key`, encrypted copies, restore, repeating deletions, `reset-owner` (check who is asking), `report`, disk encryption, 180-day logs, updating, renaming.
- [ ] `pip-audit` result, or why it could not run, is in the PR. No secrets, key, database or real data committed.
- [ ] The PR lists assumptions, test results and what was not checked. QA and security review follow.

**Ready to start:** core scope is closed, schema and routes are fixed, and nothing here waits for another task.

## Risks and edge cases

1. **A false or altered yes is the worst failure.** Build `001_init.sql`, `items.py` and `test_record.py` first. The delete triggers rely on SQLite removing the workspace row before cascading; prove that before building on it.
2. **Read then write:** never check the state outside `tx()`. Read `now` after the lock, so a wait cannot let an approval through late.
3. **Fingerprint drift:** anything that varies by request (relative dates, today's date) in the offer makes every approve fail. Keep it to stored values.
4. **`UPDATE OF` triggers** fire when a column is named, even unchanged. Update only the columns that change.
5. **`executescript`** commits any open transaction: put `BEGIN`/`COMMIT` in the migration itself.
6. **Prefix:** a hardcoded `/` in a template, JS file or redirect breaks prefixed deployments.
7. **Midnight:** the Indian date changes at 18:30 UTC. Never use SQLite's `date('now')`.
8. **Floats:** none in Python; the JS preview also works in whole paise.
9. **Names:** Hindi, emoji, quotes, `<script>` and `{braces}` must come through safely.
10. **Copy button:** the clipboard API is missing on plain HTTP; the read-only field must work.

## Suggested order

Schema, items, tally, money, offer, links; accounts and the isolation loop; clients, projects, extras; client page; messages, questions, noted
extras; Home, statement, CSV, settings, export; operator commands and packaging; the design pass at 360 px and print.
