# T-001: build the SmritiCare core

| Field | Value |
|---|---|
| Objective | Build items 1-15 of [prd.md](prd.md) (A1-A18), as designed in [architecture.md](architecture.md) and `../design/spec.md`, ready to run on one Linux server |
| Not in this task | The PRD's "Stage 2" section and S1-S6. Add no code, setting, button or dependency for it |
| Branch | `feat/smriticare-doctor-visit-file`, one PR |
| Assignee | Developer (Claude agent) |
| `allowed_paths` | `apps/smriticare/**` |
| `interfaces_frozen` | In `architecture.md`: the SQL schema, route table, configuration names, export layout. Also `docs/prd.md` and `design/**` |
| Stack | Python 3.11+, Flask, Jinja2, stdlib `sqlite3`, gunicorn, pytest. Plain JS and CSS, no build step, no CDN |

**When documents disagree:** the PRD wins on scope, `architecture.md` on routes, data and behaviour (its section 11 lists the settled
differences), `design/spec.md` on look, page order and wording. If something is still open, take the simplest reading, record it in the PR under
"Assumptions", and carry on. If a frozen item cannot work as written, make the smallest change that does and list it first in the PR.

**Not drawn in the design; use its components and voice:** stopped by mistake, entered by mistake, start again (quiet links on the medicine page);
reopen a visit; edit or delete a report; delete a person; doctors list, rename and merge; rename the family; withdraw an invite; new recovery
code; the 409, 413, 429 and 507 messages.

## Layout

```
apps/smriticare/
  README.md  Dockerfile  .dockerignore  .gitignore  gunicorn.conf.py
  requirements.txt        flask, gunicorn and their transitive packages, all ==
  requirements-dev.txt    -r requirements.txt, pytest, pytest-cov, all ==
  deploy/                 smriticare.service, nginx and Caddy examples, env.example
  smriticare/
    __init__.py  create_app(config=None), hooks, headers, error pages, prefix wrapper
    config.py  clock.py  db.py  store.py  files.py  forms.py (parsing, limits)
    auth.py      sessions, CSRF, throttle, sign-up, login, recover, join, account
    family.py    members, invites, plan, export, deletion
    public.py  sample.py   landing, privacy, sample brief
    start.py  people.py  medicines.py  reports.py  questions.py  doctors.py  visits.py  wrapup.py  follow_ups.py  home.py
    brief.py     timeline, build_brief, brief_text, build_summary, summary_text
    calendar.py  .ics
    cli.py       init, backup, reset-owner, report
    text/        __init__.py (t), en.py
    migrations/001_init.sql
    templates/  static/ (including a copy of design/tokens.css)
  tests/
```

Flat modules; no service layer, form library or base classes beyond these.

## Acceptance

Tests go through HTTP with Flask's test client and a temporary `DATA_DIR`, unless noted. Given/When/Then is in the PRD.

| | Test file | Must also cover |
|---|---|---|
| A1 | `test_accounts.py` | Missing, wrong and empty-list codes leave no rows; a valid code works and stores its channel |
| A2 | `test_access.py` | Loops over `app.url_map`: every non-public route redirects to login; report files and unknown paths too; `/` goes to `/welcome` |
| A3 | `test_brief.py` | Exactly two changes with dates, in page and text; a correction shows no change and fixes the "to" value; undone stop and void do not appear; the rule table below |
| A4 | `test_brief.py` | "No earlier visit" differs from "no changes" and from "first visit to this doctor" |
| A5 | `test_medicines.py` | On Home at 7 days, not at 8; half tablets; zero stock; dose change rebases stock; strength change clears it |
| A6 | `test_wrapup.py` | An error in one medicine row saves none of that part; the same form sent twice adds nothing |
| A7 | `test_follow_ups.py` | Due today is not overdue |
| A8 | `test_reports.py` | Renamed HTML, 11 MB, empty: message shown, no row, no file in `uploads` or `tmp`, also through the wrap-up photo; exactly 10 MiB is accepted |
| A9 | `test_accounts.py` | The removed member's next request goes to login; same after a password reset |
| A10 | `test_pages.py` + manual | Automated: no inline script or style in any page. Manual: see below |
| A11 | `test_operations.py` | New app on the same `DATA_DIR`; `init` twice; backup then restore; old backups pruned |
| A12 | `test_isolation.py` | Two families with every record type. Loops over `app.url_map`: every route with an id gives 404 for the other family, whose rows and files are unchanged. Also foreign ids in forms and queries (chosen reports, doctor, merge target, wrap-up medicines and questions, `?from=`). Source scan for raw connections |
| A13 | `test_accounts.py` | Used; exactly 7 days old; withdrawn; name taken keeps the link valid |
| A14 | `test_family.py` | The ZIP has every row and byte-identical files, no hashes, and every schema table with a `family_id` except `invites` and `used_forms`; after deletion no rows, no folder; the other family is untouched; a member gets 403 |
| A15 | `test_wrapup.py` | Photo only completes the visit; every other part added afterwards; `next` alone does not complete it; an empty part is refused |
| A16 | `test_wrapup.py` | What the doctor said, this visit's medicine changes, follow-ups with owner and date; photo-only reads "Not added yet" |
| A17 | `test_start.py` | Sign-up to brief through the steps only; each step sent twice adds nothing; leaving midway resumes from Home; a missing confirmation is refused |
| A18 | `test_operations.py` | Five counts for two channels, with day 90 and day 91; output contains no name, login or medicine from the data |

**Rule table (5.2).** Visits: diabetes doctor on day 1, knee doctor on day 5, next brief on day 9.

| Brief for | Change | Listed |
|---|---|---|
| Diabetes doctor | In the day 1 wrap-up | No |
| Diabetes doctor | Day 1, on the medicine page | Yes |
| Diabetes doctor | In the day 5 wrap-up, or on day 7 | Yes |
| Diabetes doctor | Day 0, or start date blank | No |
| New doctor | In the day 5 wrap-up | Yes, named as since the knee doctor |
| New doctor | Day 3 | No |
| Diabetes doctor | Day 5 medicines part unanswered | Warning names the day 5 visit |

Also test: missing or wrong CSRF token on every POST route; throttle limits and expiry; `next` rejecting outside addresses; plan limits;
page headers; URL prefix with and without stripping; the 30- and 90-day session ends; birth year under 18; both consent choices stored; doctor
name matching and merge; `reset-owner` ends sessions, forces a new password and refuses members; `.ics` escaping, folding, UTC conversion and
all-day form; no submitted value or token in captured logs, including after a forced error; no literal words in templates outside `t()`, except "SmritiCare".

The two route loops must fail when a new route is not covered; no silent skips.

## Definition of done

- [ ] All tests pass on Python 3.11; coverage of `smriticare/` is at least 85%.
- [ ] Every form works with JavaScript off.
- [ ] Manual A10, in a real browser at 360 px: every screen, no sideways scroll. The brief with 8 medicines, 5 questions and 5 reports prints
      to exactly one A4 page. The PR says how it was checked, with made-up data only.
- [ ] Runs without Docker by following the README in a clean virtual environment. The Docker image builds, runs as non-root with a volume
      on `/data`, and passes `/healthz`. If Docker is unavailable, say so in the PR.
- [ ] README: run locally, deploy both ways, every setting, HTTPS proxy, cron backup, encrypted copy to another machine, restore, repeating
      deletions, `reset-owner`, `report`, disk encryption, 180-day log setting, updating.
- [ ] `pip-audit` result, or why it could not run, is in the PR. No secrets, real health data, database or uploads committed.
- [ ] The PR lists assumptions, test results, and what was not checked. QA and security review follow.

## Risks and edge cases

1. **A wrong brief is the worst failure:** a doctor may act on it. A blank allergy field reads "Not recorded", never "None"; no line is dropped for
   space; void medicines never appear. Build 5.1-5.3 as pure functions with table tests before any page.
2. **Prefix:** a hardcoded `/` in a template, JS file or redirect breaks prefixed deployments. Test with `/smriticare`.
3. **Large uploads:** rejecting before the body is read shows the phone a dropped connection. Keep the 25 MiB cap above the 10 MiB check; set
   proxy examples to 26 MB.
4. **SQLite:** `executescript` commits any open transaction, so put `BEGIN`/`COMMIT` in the migration script itself. `foreign_keys` is per
   connection. Never hold a write transaction while hashing or copying files.
5. **Composite keys:** `ON DELETE SET NULL` would null `family_id`; the schema uses the default action on purpose. Test deleting a person, and a
   family, with answered questions, events, reports and follow-ups that point to visits.
6. **Midnight:** the Indian date changes at 18:30 UTC. Use `clock.today()`, never SQLite's `date('now')`.
7. **Two relatives at once:** stale medicine form, both editing what the doctor said, two people joining on one link. Do not replace the
   conditional updates with a read and then a write.
8. **Names:** Hindi, emoji, quotes, `<script>`, `{braces}` in formatted text, and `=1+1` in CSV must come through safely.
9. **Copy button:** the clipboard API is missing on plain HTTP; the fallback must work.
10. **Module name:** import `smriticare.calendar` as such; never put the package folder itself on `sys.path`, or it hides the standard library's.
11. **Pages shown once** (recovery code, invite link, temporary password) are POST responses; the text says to save it now.

## Suggested order

Schema, store, text and pure functions; accounts and the isolation loop; people, doctors, medicines, reports, questions; visits, brief, wrap-up,
start steps; Home, family, export, deletion, calendar, sample; operator commands and packaging; the design pass at 360 px and print.
