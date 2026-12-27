# Handover to a new session

Written 27 December 2026, when the work moved from a cloud session to a local one. Everything needed is on GitHub.
History and decisions: [project-log.md](project-log.md). This file says where things stand and what to do next.

## What the sponsor wants
- Two complete apps for daily-life problems: **SmritiCare** (a family's doctor-visit file) and **VachanDesk** (client approval of extra work). Not a commercial product; pricing and sales are parked.
- Claude agents only, unless the sponsor says otherwise. Cheaper models where quality allows. Plain updates, no jargon.
- **The look of both apps was rejected** ("early 2000s", "college project"). Strengthen the skills (done), show new looks (next), then rebuild.
- Nothing is deployed before the sponsor has reviewed it. Only the sponsor merges. Never push to `main`.

## Branches

| Branch | What | State |
|---|---|---|
| `claude/stoic-cerf-v103nc` (PR 3 to main) | Team, skills, research, log, this file | Ready for the sponsor's review |
| `feat/smriticare-doctor-visit-file` (PR 4 to main) | SmritiCare core, 317 tests | Approved by QA and security, old look |
| `feat/vachandesk-extra-work-approvals` (PR 5 to the first branch) | VachanDesk core, 414 tests | Approved by QA and security, old look |
| `feat/vachandesk-wrong-person` (PR 6 to PR 5's branch) | Set aside an answer from the wrong person | QA: changes needed. Security: signed off with 3 lows |
| `wip/vachandesk-wrong-person-fixes` | Failing tests for the PR 6 fix; fix **not written** | 7 tests fail in `test_billed_once.py`, as expected |
| `feat/smriticare-read-slip` (PR 7 to PR 4's branch) | AI reads a prescription photo into a draft | QA: changes needed. Security review unfinished. CI red on one library warning |
| `wip/smriticare-read-slip-fixes` | PR 7 fix, tests written, code partly done | At least 20 tests fail in the three `test_slip*` files (the run stopped at 20) |
| `feat/vachandesk-ai-drafts` (no PR) | AI turns a client message into draft extras | Built, **not checked or reviewed by anyone** |
| `feat/smriticare-new-look`, `feat/vachandesk-new-look` (no PR) | Three draft looks each in `design/directions/` | Written without a browser. **Nobody has seen them.** Not fit to show |

## Next, in this order

### 1. New looks (the sponsor's priority)
Two `ux-ui-designer` agents, one per app, on the new-look branches. Check first that each one has the Bash tool: the first pair started before the new agent files were loaded and could not open a browser.
- Three really different directions per app, the same three screens each, phone plus a real computer layout of the home screen, busy made-up content.
  SmritiCare: home before a visit, medicines with a changed dose, the doctor's brief. VachanDesk: home, one project, the page the client opens.
- Keep, rework or throw away the drafts. `design/directions/tools/` has the untested scripts from the first try; they hold old temporary paths.
- Real local fonts (OFL) and Lucide icons with licences. At least three rounds of look and fix, scored with `product-ui/references/critique.md`.
- One picture per direction and a one-page README. The orchestrator looks at them too. **Then stop: the sponsor picks one look per app.**

### 2. Rebuild the screens in the chosen look
Tokens and components first, then every screen and state. Developers use `build-slice`; QA scores screens from pictures. Words and rules in `design/spec.md` stay true.

### 3. Finish PR 6 (VachanDesk), from the wip branch
Rules are in `docs/task-wrong-person.md` ("undone newest first", "a new yes settles the warning", W5, W12 to W14).
1. **High:** ₹2,000 billed and set aside; revised to ₹3,000, yes; ₹1,000 difference billed; undoing the first billing leaves "All billed" while ₹2,000 is owed.
2. **Medium:** a note's billing undone after a difference was billed: the app says ₹3,000 was billed, only ₹1,000 was. Both are solved by undoing newest first, refused on the server and not only hidden.
3. The random test must also catch offering too little, not only billing twice.
4. Tests missing: `client.set_aside_at` ignoring the cut time; order of the client notice; wording of `flash.unbilled_held`.
5. `docs/architecture.md`: replace the "Limit: after a difference has been billed" sentence.
6. The statement drops a set-aside yes after a later **no**; only a later yes may remove it.
7. v1 no, v2 yes, v1 set aside: the old v2 link wrongly says an answer was set aside.
8. A reason made only of invisible characters is accepted.

QA's scripts: `apps/vachandesk/review-scripts/` (old paths inside).

### 4. Finish PR 7 (SmritiCare), from the wip branch
Rules are in `docs/task-ai.md` and `design/ai.md`.
1. **High:** an unread strength or timing must never show as "Already on the list". New "part not read" case.
2. BD against 1-0-1 is "Written differently from your list", never "Dose differs".
3. Boxes 0/0/0 count as blank in the slip route; today they wipe the listed dose.
4. Accuracy check: leave unread slips out of percentages; gate missed (5%), timing with name and strength (2%), slips not read (10%); pair leftovers only where strength or timing agrees; print unread slips by kind.
5. A line above the buttons: "The computer found N medicines. Count them on the slip…".
6. One time limit across all addresses when connecting.
7. "Choose what to do about Medicine 1" must point to a choice that is visible.
8. Six test gaps: follow-up date in the past; equal to the visit date; changed follow-up offer; start date on a changed row; specialty on the next visit; person check on a chosen medicine.

QA's scripts: `apps/smriticare/review-scripts/` (old paths inside).

Then the **security review**, which starts with a decision: Pillow 13.0.0 has CVE-2026-137940 and no fixed version. The advisory concerns ImageMath with a crafted TIFF; the app opens only JPEG and PNG. Verify that, then accept it narrowly with a removal condition, pin another version, or drop Pillow. Until then CI stays red; do not silence it without the review.

### 5. VachanDesk AI drafts
Read the branch critically first. In `docs/task-ai.md` the provider is called `claude` in places; the code name is `anthropic`. Merge the PR 6 fixes in, open a draft PR onto PR 6's branch, then QA and security.

### 6. After each piece
Recheck by the reviewers who found the problems, update the PR text, and give Lekha (`scribe`) the facts. Remove `review-scripts/` and the wip branches when their work is merged into the PR branches.

## Waiting on the sponsor
- Pick a look per app, once shown.
- Which AI company, a monthly budget (₹500 assumed) and an accuracy bar. About 30 real prescription photos, with permission, **never on GitHub**.
- Whether "Claude writes the code" becomes the shared rule for all projects. The default in `.claude/foundry.md` still says Antigravity.
- Server details, when the time comes. A lawyer's look at the wording; a name check.

## Never checked
Real phones, printers, screen readers, WhatsApp previews, live HTTPS, a real AI service, real prescriptions.

## Setting up locally
- Python 3.11 or newer, Node, git, `gh` signed in. On Windows the apps need WSL or Docker.
- Each app: its own virtual environment, `pip install -r requirements-dev.txt`, then `python -m pytest -q`. Running steps are in the app's README.
- The screenshot tool needs Playwright: `npm install -g playwright`, `npx playwright install chromium`, and `NODE_PATH` set to the output of `npm root -g`.
- `python3 scripts/check-foundry.py` should print `ok: 11 skills, 10 agents`.
- The weekly competitor check is paused in the cloud. Restart it only when the sponsor asks.
