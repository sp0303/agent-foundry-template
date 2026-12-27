# T-004: "This answer wasn't from my client"

| Field | Value |
|---|---|
| Objective | An answer given by the wrong person stops counting, stays on record, and can be asked again, without letting an owner quietly undo a real client's yes |
| Starts, branch | Now, from `4e6813a` plus this file; `feat/vachandesk-wrong-person`, its own PR. Merged before [task-ai.md](task-ai.md) |
| `context_refs` | [architecture.md](architecture.md) 3, 5.1-5.5, 5.7, 5.11; `../design/spec.md` 3.1, 3.7, 4 |
| `allowed_paths` | `apps/vachandesk/**`, except `docs/prd.md`, `docs/task*.md`, `design/**` |
| `interfaces_frozen` | `001_init.sql`; the SQL, routes and offer key below; existing routes, settings and `/c/` addresses; the meaning of stored `shown_json` |
| Budget, assignee | One PR, no new dependency; Developer |
| Escalation | Something here cannot work, or a real yes could vanish unseen: stop and ask the architect. Scope or wording: the BA |

## Design

**One move, not reversible.** On an approved or declined extra or scope the owner opens **This answer wasn't from my client**, types a reason (required, 500 characters, only the owner sees it) and confirms. In one transaction every link sent for it, all versions, is cut, and one `set_asides` row is added. The item, approval, name, time and `shown_json` are not touched. K3 still holds: the record is annotated, never rewritten.

**A no gets the same treatment.** A stranger's no stops a noted extra from counting, shows "the client said no" beside money billed, and greets the real client with "You said no to this".

**Then the owner chooses:** **Send it again** (same wording and price, new link, one press) or **Change it first** (the existing revise). Both make a new version, because an answered item can never take a second answer. Both count towards the extras and versions limits; setting aside itself needs no room.

**Why it cannot be quiet:**

| Who | Sees |
|---|---|
| Whoever holds a link to the set-aside item | Still 410 with no title, price or name, plus: "An answer given here was set aside on {date}. The business says it wasn't from its client. If it was you, ask them about it." |
| The client, on every later version, above the form | "An earlier answer to this was set aside: yes to ₹4,000, on 24 June 2026. {business} says it wasn't from you. If it was, talk to them before you answer." Never the typed name or the reason. It is part of the offer, so it is frozen into the new yes |
| Anyone given the statement | A last section, "Answers set aside by {business}, not counted": title, yes or no, amount, date answered, date set aside. A row leaves only when a later version has a **yes** that stands; a later no does not remove it, or an owner could hide a real yes by answering the new link themselves |
| The owner | Grey stamp SET ASIDE, never PAKKA; the full record with name, date set aside and reason; both events in the timeline |

A link never proved who said yes (architecture 5.5). This leaves a dishonest owner visible, not powerless; say so in the README, not "cannot be abused".

**Money.** A set-aside item is in no total, goodwill, delivery date, unbilled list or client figure. A note it was asked about counts again as a note.

**Already billed: allowed, and the billing stays.** Home, project page, item page and CSV (amount 0.00, confirmation "Answer set aside") say "You billed ₹4,000 for this, and that answer was set aside" until **Undo billed**. Every later version's page says it too, so the owner does not bill twice. If its note was billed first, the amount is only what was billed on top of the note.

**Billings on the same work are undone newest first.** What a billing was for is worked out from the ones before it, so taking back an earlier one while a later one stands would hide money still owed, or warn about money never billed. The server refuses it (409, nothing changes): "Undo the later billing first", with a link to it. Pages offer **Undo billed** only for the newest standing billing of that work.

**A new yes settles the warning.** Once a later yes stands for at least what was billed, the money has a yes behind it: Home, project and CSV drop the warning, and the later version says "₹2,000 of this is already billed". For a lower price they say "You billed ₹X more than agreed", as for a note. The set-aside item's own page keeps the fact either way.

**Scope.** Setting aside a yes to the starting scope unlocks the project, unless another yes still stands, and lets the scope be sent again.

**Kept as is:** `first_approval_at` and `first_billed_at` stay set (operator counts). Questions a stranger asked stay on the old version.

## Data: `002_set_asides.sql`

```sql
BEGIN;
CREATE TABLE set_asides (                       -- the owner says this answer was not the client's
  item_id INTEGER PRIMARY KEY,
  workspace_id INTEGER NOT NULL,
  reason TEXT NOT NULL CHECK (trim(reason) <> ''),
  set_aside_at INTEGER NOT NULL,
  FOREIGN KEY (item_id, workspace_id) REFERENCES items(id, workspace_id) ON DELETE CASCADE
);
CREATE INDEX set_asides_workspace ON set_asides(workspace_id);

-- What the app reads. A set-aside item is neither 'approved' nor 'declined' here.
CREATE VIEW items_now AS SELECT
  i.id, i.workspace_id, i.project_id, i.kind,
  CASE WHEN s.item_id IS NULL THEN i.status ELSE 'set_aside' END AS status,
  i.version, i.replaces_id, i.confirms_id, i.form_key, i.title, i.details, i.included, i.not_included,
  i.delivery_date, i.price_paise, i.no_charge, i.value_paise, i.extra_days, i.gst_mode, i.valid_until,
  i.agreed_on, i.note, i.link_nonce, i.link_hash, i.created_at, i.sent_at, i.expires_at, i.closed_at,
  i.decline_reason, i.nudged_at, i.link_dropped_at,
  CASE WHEN s.item_id IS NOT NULL THEN i.status END AS answer,      -- 'approved' or 'declined'
  s.set_aside_at, s.reason AS set_aside_reason
FROM items i LEFT JOIN set_asides s ON s.item_id = i.id;

CREATE TRIGGER set_asides_start BEFORE INSERT ON set_asides
WHEN NOT EXISTS (SELECT 1 FROM items WHERE id = NEW.item_id AND workspace_id = NEW.workspace_id
                 AND status IN ('approved','declined'))
  OR EXISTS (SELECT 1 FROM set_asides WHERE item_id = NEW.item_id)
  OR NOT EXISTS (SELECT 1 FROM dead_links WHERE link_hash = COALESCE(
    (SELECT link_hash FROM fresh_links WHERE item_id = NEW.item_id ORDER BY rowid DESC LIMIT 1),
    (SELECT link_hash FROM items WHERE id = NEW.item_id)))
BEGIN SELECT RAISE(ABORT, 'only an answer with a cut link can be set aside, once'); END;

CREATE TRIGGER set_asides_fixed BEFORE UPDATE ON set_asides
BEGIN SELECT RAISE(ABORT, 'set aside stays'); END;

CREATE TRIGGER set_asides_keep BEFORE DELETE ON set_asides
WHEN EXISTS (SELECT 1 FROM workspaces WHERE id = OLD.workspace_id)
BEGIN SELECT RAISE(ABORT, 'set aside stays'); END;

CREATE TRIGGER fresh_links_set_aside BEFORE INSERT ON fresh_links
WHEN EXISTS (SELECT 1 FROM set_asides WHERE item_id = NEW.item_id)
BEGIN SELECT RAISE(ABORT, 'answer was set aside'); END;

-- One live scope: an index cannot look at set_asides, so items_keep_id alone now holds this rule.
DROP INDEX one_scope;
DROP TRIGGER items_keep_id;
-- Recreate items_keep_id word for word from 001, except its last clause:
--   OR (NEW.kind = 'scope' AND NEW.status IN ('sent','approved')
--       AND NOT EXISTS (SELECT 1 FROM set_asides WHERE item_id = NEW.id)
--       AND EXISTS (SELECT 1 FROM items o WHERE o.project_id = NEW.project_id AND o.id <> OLD.id
--                   AND o.kind = 'scope' AND o.status IN ('sent','approved')
--                   AND NOT EXISTS (SELECT 1 FROM set_asides WHERE item_id = o.id)))
DROP TRIGGER projects_locked;
-- Recreate projects_locked word for word, except its test:
--   WHEN EXISTS (SELECT 1 FROM items i WHERE i.project_id = OLD.id AND i.status = 'approved'
--                AND NOT EXISTS (SELECT 1 FROM set_asides WHERE item_id = i.id))
PRAGMA user_version = 2;
COMMIT;
```

No `approvals` trigger changes: a second yes, an edit or a deletion is refused exactly as before.

## Code rules

- **Read items only through `items_now`**: `store.find`/`get` map the table `items` to it, and every `FROM items` or `JOIN items` in `items.py`, `offer.py`, `extras.py`, `projects.py`, `settings.py` and the export changes. Writes still go to `items`. Raw reads stay only in `cli.py` and `links.py`; a source-scan test holds this. Code that asks for `approved` then leaves set-aside items out by default, so a forgotten place undercounts rather than bringing a stranger's yes back.
- `items.set_aside(store, item_id, reason)` is the only writer of `set_asides`. `view_state` returns `set_aside` for the item itself before looking at later versions.
- If a newer version was already sent, the stranger could follow the old link to it: it gets a fresh link in place, as the cut-off does today, and the owner lands on its send sheet. Otherwise the owner lands on the item page.
- `offer.build` adds `set_aside` (list of `answer`, `at`, `price_paise`, `no_charge`, oldest first, from earlier versions) **only when there is one**. `v` stays 1, and open pages without it keep their fingerprint.
- `timeline` uses `answer` for the closing event and adds one at `set_aside_at`. `tally.project` gains the set-aside billed rows, shown the way refused notes are.
- "Send it again" uses the ordinary send text, not "I've updated {title}".
- Home: a set-aside item with no later version sits in "Recently closed" for 30 days. Export: `items` comes from the view; add `set_asides`.

| Method | Path | Does | Errors |
|---|---|---|---|
| POST | `/items/<id>/set-aside` | `reason`. Pressed twice: nothing changes, the first reason stays | 400 no reason; 409 not answered |
| POST | `/items/<id>/send-again` | New version of a set-aside extra, sent, valid 7 days; then its send sheet. Pressed twice: goes to the version already open | 409 not set aside, a newer draft exists, or a limit |

`/items/<id>/wrong-person` answers 409 when the newest sent version is set aside. A scope is sent again with the existing `/projects/<id>/scope`.

## Also in this task

1. **Kara's low, unlimited cut-offs.** At most **20 fresh links** for one extra or scope, all versions together. The next press still cuts, which must never be refused, but makes no fresh link; an open version is withdrawn in the same step, and the page offers **Make a new version** (or sending the scope again). Pressing again adds no row. So `dead_links` and `fresh_links` are bounded by versions + 20.
2. **A fault found while planning, by reading, not running:** after a cut-off, opening an **older** version's page asks for the text `item.link_cut.wrong_person`, which does not exist, and `t()` raises, so the owner gets a 500. Write the failing test first, then add "This link was cut off. It no longer works."
3. **PAKKA stays.** The stamp is a deliberate Hindi word, not a leftover: `prd.md` (opening lines) keeps it as everyday Hindi for "confirmed", and `spec.md` 3.1 and 5 specify it. Only the product name was dropped (`go-to-market.md`). Do not rename it.

## Acceptance (`test_set_aside.py`, over HTTP)

- **W1** Given ₹50,000 with yeses of ₹4,000 and ₹2,500, when the ₹4,000 one is set aside, then Home, project, clients list, statement and another extra's client page all say ₹52,500, and goodwill, delivery days and unbilled CSV leave it out.
- **W2** Given a set-aside yes, then its item and approval rows are byte-identical to before; direct SQL to update, delete or replace the `set_asides` row, to set aside an open item or one with a live link, or to add a fresh link to it, raises.
- **W3** Given it is sent again, then the client's page has the notice with answer, price and date but not the stranger's name or the reason; their yes counts once and its `shown_json` holds the notice. The same after the price is changed first, and two versions later.
- **W4** Given any old link, then GET and every POST answer 410 with the set-aside sentence and no title, price or name; an answer in flight is refused; opening it writes nothing.
- **W5** Given a set-aside answer and no later standing one, then the statement lists it under its own heading, never with "Approved by"; a later no leaves the row; once a later version has a yes the row is gone.
- **W6** Given it was billed, then the warning shows in all four places and on the later version until undone; undoing never says "put back in the unbilled list". Repeat with a billed note confirmed at a higher price: the note counts, and only the difference is warned about.
- **W12** Given ₹2,000 billed and set aside, then a yes at ₹3,000 with the ₹1,000 difference billed, when the first billing is undone from any page or by a stale form, then it is refused and names the later one; undone newest first, ₹1,000 and then ₹3,000 come back as not billed. The same with a billed note and a billed difference. In random histories, what is offered plus what was really billed always equals what is agreed, or the shortfall is shown on Home (the held note).
- **W13** Given the later yes is higher, equal or lower than what was billed, then the warning is gone, gone, or "more than agreed".
- **W14** Given a dead link whose own answer was not set aside, then the page does not say it was. Given a reason of only invisible characters, then 400.
- **W7** Given a no on a noted extra, when it is set aside, then the note counts again and "the client said no" is gone.
- **W8** Given a confirmed scope, when it is set aside, then the project unlocks and the scope can be sent and confirmed again; with another yes standing it stays locked; two live scopes are still impossible, also by direct SQL.
- **W9** Given an empty reason, an open, draft, noted or withdrawn item, another workspace's item or no CSRF token, then nothing changes. Two presses at once, and set-aside against revise, leave one row and one new version.
- **W10** Given 25 cut-offs of one extra, then there are at most 20 fresh links, every handed-out link but the current one is dead, and no open item is left with a dead link.
- **W11** Given a filled version-1 database, when `init` runs, then a copy is made first, every row and figure is unchanged, and deleting a workspace still removes everything.

## Definition of done

- [ ] W1-W14 and all existing tests pass; coverage of `app/` stays at 85% or more. Two tests may change only as follows: `test_migration_copies_an_existing_database_first` uses the next free number, and `dump` in `conftest.py` includes `set_asides`.
- [ ] New pages checked at 360 px, by keyboard, without JavaScript, and in print. All text is in `en.py`.
- [ ] `architecture.md` updated: 3 (002, the view), 4, 5.1-5.5 (including what a dead link may say), 5.7, 5.11, 10. README: restore step 8 adds "set aside again any answer you had set aside since the backup". Privacy page: a set-aside answer stays on record.
- [ ] Designer adds the stamp, notice, statement section and button to `design/spec.md` in the same slice; the wording above is the starting point. BA adds the rule to `prd.md` as K16.
- [ ] PR lists assumptions and what was not checked. QA and security review passed; ask security to look at the new sentence on dead links.

**Ready to start:** yes; nothing waits for another task.

## Risks

- `DROP INDEX one_scope` removes a guard: prove W8 by direct SQL before going on.
- SQLite removes the workspace row before cascading; `set_asides_keep` relies on that, like its siblings (W11).
- The view must list columns one by one: `i.*` beside a second `status` gives two columns of that name.
