# VachanDesk design spec

Companion files: `tokens.css`, `client-page-mockup.html`. Scope is `../docs/prd.md`. Routes and data belong to `docs/architecture.md`; screens are named here, not addressed.

## 0. Point of view

A shop counter bill book. Each extra is a **chit** (white, torn foot). Money adds up in a **tally**: a column of figures with a double rule above the total. A yes lands a violet **rubber stamp**. Highlighter yellow marks the one figure that matters. Top bar is solid ink, buttons are chunky, figures are heavy and condensed.

**What we lead with** is the tally, not the approval link: money approved and not yet billed, each project's true total, and goodwill given away. Home, the Project page and the landing page open with it. The client page stays the best-made screen, but is not the sales pitch.

Unlike SmritiCare: cool grey and violet, not green board and ballpoint blue; torn chits and large totals, not slips of rows; rounded chunky buttons.

Voice: a friendly person, not a contract. Say "yes", "extra", "total". Avoid "hereby", "terms", "authorise", "client portal".

## 1. Navigation

Signed in: top bar with the wordmark "VachanDesk" and three items: **Home**, **Clients**, **Settings**. A primary button **New extra** sits in the bar on wide screens and fixed at the bottom on phones (not on the send sheet or the statement, where it would cover content and compete with the real action). No icons without words, no hamburger.

Tree: Home / New extra / Extra page; Clients / Client page (freelancer view, titled with the client's name) / Project page / Statement; Settings.

Client link: no navigation, no sign-in, no promotion above the fold. One screen.

Back links are text at top left naming the parent ("< Sharma website").

## 2. Flows

**First sent extra:** Landing > Sign up > Recovery code > Business details > Home (empty) > New extra (with "New client" and "New project" opened inline) > Send sheet > WhatsApp > Extra page "Waiting".

**Fast path:** Home > New extra: Project, What's extra, Price, button **Send**. Four fields or fewer. Save freezes the wording, then the Send sheet opens. Two taps after typing.

**Client approves:** link > read chit > type name > **Yes, go ahead** > stamped state.

**Client declines:** **No, not this** reveals reason (optional) and **Send my no** > declined state.

**Client asks:** **Ask a question** reveals a box and **Send question** > question shows on the page as "Waiting for a reply" > freelancer sees it on Home > replies on the Extra page > **Send reply** > Send sheet with the "answered" message > client sees it on the same link; approve still works.

**Nudge:** Home row > **Nudge** > opens WhatsApp with the nudge text (one tap). Without a phone number, opens the Send sheet. Label afterwards: "Nudged today".

**New version:** Extra page > **Change and resend** > confirm "The old link will stop taking a yes." > New extra, prefilled > **Send new version**. Until it is sent the old link says the business is updating it; afterwards it links to the new one.

**Starting scope (optional):** Project page > **Get a yes on the starting scope** > Send sheet > same client page layout, titled "Here's what we agreed to start".

**Wrong person answered:** Extra page > **This answer wasn't from my client** > reason > **Yes, set it aside** > **Send it again** or **Change it first** (3.7).

## 3. Screens

Every form: label above field, hint below label, errors below field starting with "!" and the fix, plus a summary box at top that takes focus. Kept values survive errors. Button shows "Sending..." and disables after one press. Success is a one-line banner with `role="status"`.

### 3.1 Client page (hero)

Content order:
1. From line: **business name** (large), "sent you an extra to confirm", contact phone as a link (never wraps inside the number).
2. Status line: "Needs your yes by 30 June".
3. Chit: project title ("For: Sharma Foods website"); extra title (h1); details; price with "excluding GST"; "Adds 3 days".
4. Tally: "Total so far", "This extra", double rule, **"New total if you say yes"**; "Delivery moves from 10 July to 13 July".
5. Question thread, if any.
6. Field **Your name**, hint "So there's no mix-up about who said yes." Primary **Yes, go ahead** (21px, weight 800: the strongest control text on the page). Beneath: "You're saying yes to ₹4,000 (excluding GST)."
7. Secondary: **Ask a question**, **No, not this** (native `details`, work without JavaScript).
8. Honest line, then "VachanDesk keeps a written note of what was agreed. No account needed. No payment here."

If no date is set, omit the delivery row. If 0 days: "No change to delivery".

States (same page; status line and stamp change; controls removed unless stated):

| State | Shows |
|---|---|
| Sent | as above |
| No charge | price "No charge", "Usually ₹3,000"; total row "Total stays ₹54,000"; button still "Yes, go ahead" |
| Approved (just now) | stamp **PAKKA**; h2 "Done. It's confirmed."; "Approved by Neha Sharma on 24 June 2026, 4:12 pm IST"; "Keep this link. It will always show what you agreed." **Print or save** |
| Already answered (revisit or double tap) | same as Approved or Declined, heading "Already confirmed" or "Already answered"; no answer buttons |
| Declined | "You said no to this." reason quoted; "Changed your mind? Message {business}." |
| Expired | "This one has expired." "It was open until 30 June. Ask {business} to send it again." Details stay, greyed label |
| Being replaced (new version not yet sent) | "{business} is updating this." No buttons |
| Replaced (new version sent) | "There's a newer version of this." Old price struck through with the word "Old". Primary button **See the newer version** |
| Withdrawn | "{business} took this one back." No buttons |
| Answer set aside (any link sent for it) | h1 "This link no longer works." then "An answer about this was set aside on {date}. The business says it wasn't from its client. If it was you, please ask whoever sent you this link." No title, price, names, stamp or buttons |
| Question waiting | thread shows "You asked" and "Waiting for a reply"; all actions remain |
| Answered | "{business} replied" above the actions |
| Empty name | "! Type your name so we know who said yes." focus moves to field |
| Save failed | "! That didn't go through. Nothing was recorded. Try again." |
| Not found | "This link doesn't work. Check you copied all of it, or ask the person who sent it." |

**Notice on a later version**, after an answer was set aside: a plain box (`.banner--wait`, `role="note"`, no icon, no "!") after the tally and thread, directly above **Your name**.

- Heading (bold text): "About an earlier answer"
- One line per set-aside answer, oldest first: "A yes to ₹4,000, given on 24 June 2026, has been set aside." Variants: "A no to ₹4,000, ...", "A yes at no charge, ...", "A no at no charge, ...".
- Then: "{business} says it wasn't from you. If it was, please talk to them before you answer."

Never the typed name or reason. It is part of what the client saw, so it stays on the page and its print after they answer. Once they have answered it is history: quiet text (no amber box), past tense, no instruction, under the same heading: "Before you answered, an earlier yes to ₹4,000, given on 24 June 2026, had been set aside. {business} said it wasn't from you." (likewise "no", and "at no charge"). The stored record does not change.

The totals on Approved show the figures as they were approved. Never show other extras, lists or the freelancer's notes.

Nothing is recorded by opening the page: approve, decline and question are form posts only.

### 3.2 Landing
1. Bar: VachanDesk, **Sign in**.
2. h1 "Know what you haven't billed yet." Sub: "Every 'one small change', priced, agreed and added up. See each project's true total, and what you gave away free." Primary **Start free**.
3. A sample tally, labelled "Example" (HTML, not an image): big marked **₹6,500** "approved, not billed yet"; "Sharma Foods website: agreed ₹50,000, now ₹56,500"; "Goodwill given away: ₹3,000".
4. "Sound familiar?" three quotes: "Just one small change." "Can you add one more page?" "We never agreed to that."
5. "How it adds up": "Write the extra and its price." "Your client says yes from WhatsApp." "It joins the total, ready to bill." Sample stamped chit.
6. Plain: "A written record, not a contract. No invoices, no payments. Free for now." **Start free** again.

Never headline the approval link or claim nobody else does this.

### 3.3 Sign up, sign in, recovery
- Sign up: **Login name** (hint "What you'll type to sign in"), **Password** (hint "At least 8 characters", Show toggle), **Sign-up code** (only when open sign-up is off). Primary **Create my account**. Errors: "! That login name is taken. Try another." "! That code doesn't work. Check it with whoever gave it to you."
- Recovery code (shown once): code in large spaced figures, **Copy code**, checkbox **I've saved it somewhere safe**, primary **Continue**. Text "This is the only way back in if you forget your password."
- Business details: **Business name**, **Phone**, **GSTIN (optional)**, **Prices are** (radio: excluding GST / including GST), primary **Save and continue**.
- Sign in: **Login name**, **Password**; **Sign in**; link "Forgot password?". Error "! Login name or password isn't right."
- Recover: **Login name**, **Recovery code**, **New password**; **Set new password**; then shows a fresh code if the architect rotates it.

### 3.4 Home
Order:
1. h1 "Your tally".
2. **The headline figure**, largest thing on screen, marker-highlighted: "₹6,500", "approved, not billed yet", "across 2 extras". Links to list 6.
3. **True totals**: one ruled row per project with approved extras: project and client, "Agreed ₹50,000", "Now **₹56,500**". Up to 5, largest difference first; **All clients** for the rest.
4. **Goodwill given away**: "₹3,000", "in work you didn't charge for" (all projects, all time).
5. **Questions to answer** (name, question, **Reply**).
6. **Said yes, not billed** (title, client, price, **Mark billed**).
7. **Waiting for a yes**, oldest first (title, client, price, "Sent 4 days ago", "Expires in 2 days", **Nudge**).
8. **Recently closed** (declined, expired, set aside) with **Send again**.

Set-aside answers are in no figure in items 2 to 4 or in list 6. One with no later version sits in list 8 for 30 days: title, client, status word **Set aside**, "Set aside on {date}", button **Send it again**. If it was billed, a row where "the client said no" rows show: title, client, "You billed ₹4,000 for this, and that answer was set aside", **Undo billed**; it stays until undone.

Waiting money is never added into items 2 to 4. A short jump line under the headline, "1 question, 3 waiting", links to 5 and 7 so urgent work stays one tap away.

Empty (new): headline "₹0", "Nothing unbilled yet. Next time someone says 'just one small change', put a price on it." **New extra**. All billed: "₹0. All billed. Nice." Hide other empty sections and zero goodwill.
Success: "Marked as billed." with **Undo**; headline updates.

### 3.5 New extra
Order: **Project** (select grouped by client, last used preselected, last option "+ New project"), **What's extra?** (placeholder "e.g. One more landing page"), **Price (₹)** (`inputmode="decimal"`), primary **Send**. Then a closed `details` "Add more": **Details** (hint "What your client will read"), **Extra days** (default 0), **Valid until** (date, default +7), checkbox **No charge this time** (turns Price label into **Normal value (₹)**). Secondary **Save draft**.
Inline new project: **Client name**, **Contact person**, **Phone**, **Project title**, **Agreed price (₹)**. The four-field limit applies to an existing project.
Errors: "! Say what the extra is." "! Enter a price, like 4000 or 4000.50." "! Pick today or a later date."
Live preview line (JS, `aria-live="polite"` on blur): "New total: ₹58,000".

### 3.6 Send sheet (a page, not a modal)
"Ready to send" (chit summary, "Locked: to change it, send a new version."). Primary **Send on WhatsApp**; secondary **Copy link** (becomes "Copied"; without JS, a selectable read-only field **Link**), **Email** (only if email exists). Link **Done**.

### 3.7 Extra page
Chit as the client sees it, status word, sent/valid dates, thread with field **Your reply** and **Send reply**; timeline. Actions by state:
- Draft: **Send**, **Edit**, **Delete draft** (confirm "Delete this draft?").
- Sent: **Nudge**, **Copy link**, **Change and resend**, **Withdraw** (confirm "Your client's link will say you took it back.").
- Approved: stamp, record block (name, time, exact wording), **Mark billed**; once billed, "Billed" with **Undo billed**. The approval record is never editable; billing is tracked separately. A billed note confirmed at a higher price shows "₹2,000 of this is already billed" and only the difference is unbilled; at a lower price "You billed ₹X more than agreed" and nothing is owed (same on Home, project, CSV). A billed note the client refused shows "You billed ₹X for this, and the client said no" with **Undo billed** and **Remove** until one is used.
- Sent, any state: **This link reached the wrong person** (confirm "Every link sent for this stops working for good. You get a fresh one to send.", on an answered item add "The answer still counts.", **Yes, cut off the links**). Then the send sheet with a fresh link for the same version and "The old links no longer work. Here is a fresh one to send." The client sees only "This link no longer works. Ask the business for a new one". After a restore, Home lists **Send these links again**. An older version whose link was cut shows "This link was cut off. It no longer works." After 20 fresh links: "This link was cut off. No more fresh links for this one." with **Make a new version** (scope: **Get a yes on the starting scope**).
- Declined, expired, withdrawn: **Make a new version**.

**Setting an answer aside** (approved or declined, extra or scope). Quiet button **This answer wasn't from my client**, after billing controls and above the cut-off button. It opens in place (the usual confirm `details`; a 400 returns with it open):

- "Use this only if someone else answered. It stops counting, and every link sent for it stops working."
- "It isn't hidden: the record stays, old links and the next version say it was set aside, and the statement lists it. You can't undo this."
- Field **Why wasn't it from your client?** (required, `maxlength="500"`), hint "Only you see this. For example: the link was forwarded to someone else." Error "! Write a short reason first."
- Button **Yes, set it aside** (`--danger`).

Then: banner "Set aside. It no longer counts." If a newer version was already sent, its send sheet instead: "Set aside. The old links no longer work. Here is a fresh one to send."

**Extra page, set aside:**
1. Status word **Set aside**, grey stamp **SET ASIDE** (never PAKKA or NO, and they are removed). h2 "This answer is set aside. It doesn't count."
2. Chit (its tally lines, if any, under the small heading "As it was sent": they are not the current total), then "The record": "Said yes: {name}, {date and time}" (a no: "Said no on {date and time}", plus their reason if given), the exact wording, "Set aside on {date}", "Your reason (only you see this)".
3. "Ask again?" with primary **Send it again** ("Same words and price, on a new link, open for 7 days.") and quiet **Change it first** ("Edit the words or price, then send."). No Mark billed, Nudge or Copy link.

Scope: **Send it again**; **Change it first** opens Edit project, only while unlocked. A newer version exists: show only **See the newer version**. A plan or version limit: the usual limit message.

"Send it again" opens the send sheet with the normal send message, not "I've updated". Timeline keeps "Approved: {title}" or "Declined: {title}" and adds "Set aside: {title}".

### 3.8 Clients
List: client name, contact, "2 projects", amount to bill. Primary **Add client**. Empty: "No clients yet. Add the one who keeps asking for more."
Client form: **Client name**, **Contact person**, **Phone**, **Email (optional)**; **Save client**. Error "! Enter a 10-digit mobile number."
Client page (freelancer): contact details, projects with current total, **New project**, **Edit**. Empty: "No projects yet."
Project form: **Project title**, **What's included**, **What's not included**, **Agreed price (₹)**, **Delivery date (optional)**; **Save project**.

### 3.9 Project page
Title, client; big tally: "Agreed price", "+ Approved extras (2)", "True total"; below it "Not billed yet: ₹6,500" (marked) and "Goodwill given away: ₹3,000"; "Delivery 15 July (was 10 July)". **New extra** (primary), **Statement**. Extras list with status, **Mark billed**, or "Billed" with **Undo billed**. "Scope" (included, not included). Timeline, newest first. Empty: "No extras yet. The total is just the agreed price."
Agreed price and scope are editable (**Edit project**) until the client confirms the scope or any extra is approved. After that those fields are read-only, with "Locked now that your client has said yes. Add an extra instead."
A set-aside extra stays in the list with status **Set aside** and counts in no figure. Setting aside the scope yes unlocks the project unless another yes stands.

**"Billed, then set aside" warning:** "You billed ₹4,000 for this, and that answer was set aside" (plain text as the refused-note line, not colour alone) with **Undo billed**. Shows on Home (3.4), this project's row, the extra page (above the chit), and the CSV (amount 0.00, confirmation "Answer set aside"). On every later version's extra page, owner only: "You already billed ₹4,000 for this, on an answer that was set aside. Don't bill it twice." with the same button. If its note was billed first, the amount is only what was billed above the note. While such money is billed, the note is not offered as unbilled anywhere, and marking it billed is refused: "! Not marked. You already billed money for this, on an answer that was set aside. To bill it here instead, undo that billing first." A later yes offers only what goes beyond what was billed. After undo: "Billing undone. Nothing is owed for this, because the answer was set aside.", or "Billing undone. What you noted is back in the unbilled list.", or "Billing undone. The newer version is now in the unbilled list."

### 3.10 Settings
Business details form (3.3) with **Save**; "Plan: Free" with limits; **Download all my data** (one at a time); **Sign out**; **Delete workspace**: explains "All data goes and client links stop working.", field **Type your business name to confirm**, red **Delete everything**. Error "! That doesn't match."

### 3.11 Not found and error
"Nothing here." with **Go home** (signed in only). Server error: "Something broke on our side. Try again in a minute."

Each Home list shows 20 rows, then **Show all N**; that view pages 100 at a time with **Previous**, **Next** and **Show fewer**. Totals and counts always cover everything.

## 4. Statement (print)

Figures never wrap, on screen or paper; long titles wrap instead. A year is shown when it is not the current one or the two dates differ in year, and always on approved pages and statements. A plan limit reached on any form keeps what was typed and says which limit.

A4 portrait, black on white, one page for typical projects; more extras flow onto page 2 with the table head repeated. Order: business name, phone, GSTIN; "Statement of agreed work", date; client, project; included / not included; table **Extra | Approved by | When (IST) | Days | Amount** (no-charge rows read "No charge (value ₹3,000)"); tally (agreed, extras, **total**, goodwill, delivery); "Prices excluding GST."; honest line. Approved extras; then noted ones in their own table headed "Noted by {business}, not confirmed by link" (never "you": the client reads this). A confirmed scope shows who and when, else "Starting scope not confirmed by link". Screen has **Print**; `@media print` hides bar and buttons, keeps rows unbroken. Empty: "No approved extras yet."

**Last section**, only when it has rows, after the tally and notes: h2 "Answers set aside by {business}, not counted", line "{business} says these answers weren't from its client." Table **Extra | Answer | Amount | Answered | Set aside**; Answer reads "Said yes" or "Said no"; no-charge amount "No charge". No names, reasons, stamps or totals. Reflows like the tables above. A row leaves once a later version has an answer that stands.

## 5. Components and states

| Component | Classes (suggested) | States |
|---|---|---|
| Button | `.btn`, `--primary`, `--quiet`, `--danger` | hover (darker border), focus, active (2px press), disabled, sending. Set `font: inherit` first, then size and weight |
| Field | `.field` | default, focus, error (`aria-invalid`, `aria-describedby`), disabled |
| Headline figure | `.headline` | amount owed, zero, all billed |
| Chit | `.chit` | open, closed (grey label), replaced (struck price) |
| Tally | `.tally` | with delivery, without, goodwill |
| Stamp | `.stamp` | approved "PAKKA" (violet), declined "NO" (red), "EXPIRED", "REPLACED", "WITHDRAWN", "SET ASIDE" (`--set-aside`, grey, same size as the other grey stamps) |
| Status word | `.status` | Draft, Waiting, Approved, Declined, Expired, Withdrawn, Replaced, Billed, Set aside (grey) |
| Row | `.row` | ruled list line, not a card |
| Thread | `.thread` | waiting, answered |
| Banner | `.banner` | success, error |
| Bar | `.bar` | current item underlined, `aria-current` |

Stamp: CSS only, double border, uppercase, rotated -8deg, overlaps the chit's top right without covering text (on narrow screens it sits above the price). Enters by scaling 1.3 to 1 over `--speed`; none with reduced motion. It is `aria-hidden`; the heading says the same.
Torn foot: CSS gradient on `.chit::after`, decorative.

## 6. Visual system

- Type: body 17px/1.5; section 21px/700; title 28px/800; price and headline figure 56px/800 condensed, `font-variant-numeric: tabular-nums` (headline may drop to 40px for long amounts on phones).
- Money: Indian grouping, paise only when non-zero, then two places (₹4,000; ₹4,000.50). Dates "24 June 2026"; times IST.
- Space: 4px scale; chit padding 20px phone, 32px wider.
- Responsive: **phone** (from 360px) single column, 16px gutters, full-width buttons, long titles wrap, totals never truncate. **Tablet** (640px) centred 32rem column; forms same. **Desktop** (960px) Home: headline spans the top, then tally sections left and action lists right; Project: tally right, list left; DOM order kept. Client page stays one centred column.

## 7. Accessibility

- Semantic headings, `main`, lists, real tables on Statement. Skip link.
- Focus order equals content order; 3px ring, offset 2px; on the ink bar use `--focus-on-ink` (yellow in light, dark ink in dark mode, where the bar is pale). After a post, focus goes to the result heading or error summary (`autofocus` or small JS).
- Targets 48px; inputs 17px (no iOS zoom). 200% zoom and 320px reflow.
- Status is always a word; errors have "!" and text; struck prices carry "Old".
- Tally uses a `dl`, so figures read with their labels.
- No inline style or script; scripts only enhance (copy, preview, sending state).

## 8. Contrast (computed from tokens.css)

All pairs below were computed and pass WCAG 2.2 AA in both themes. Re-run if a token changes.

| Pair | Needs | Light and dark |
|---|---|---|
| ink on chit; ink on counter; ink-2 on counter | 4.5 | pass |
| on-stamp on stamp; stamp on chit | 4.5 | pass |
| on-marker on marker; on-ink on ink (bar) | 4.5 | pass |
| no on no-wash; wait on wait-wash; off on off-wash | 4.5 | pass |
| off on chit (SET ASIDE stamp): 6.9:1 light, 8.5:1 dark | 4.5 | pass |
| edge on chit; edge on counter | 3 | pass |
| focus-on-ink on ink (bar focus ring) | 3 | pass |

The focus ring first failed in dark mode (yellow on the pale bar, 1.09:1); the dark token is now `--on-ink`, the same colour pair as on-ink on ink. `--rule` is decoration only.

## 9. Copy and messages

**Honest line** (client page, landing, statement):
"This is a written record of what you both agreed. It isn't a legal contract or an e-signature."

**Send (WhatsApp):**
> Hi {contact}, adding this up so we're on the same page: {title}, ₹{price} {gst}. Have a look and tap yes if it's good: {link}
> Thanks! {business}

**No charge:**
> Hi {contact}, {title} is on us this time (usually ₹{value}). Just tap yes so it's noted: {link}

**Starting scope:**
> Hi {contact}, here's what we're starting with for {project}. Have a quick look: {link}

**Nudge:**
> Hi {contact}, a quick one when you get a minute: {title} is still waiting for your yes. {link}
> No rush, just don't want it to slip.

If 1 day or less is left, last line: "It's open till {date}."

**Answered:**
> Hi {contact}, I've replied to your question about {title}. It's on the same link: {link}

**New version:**
> Hi {contact}, I've updated {title}. Please use this new link: {link}

**Email subject:** "{title} for {project}: your yes needed"; body is the send message.

All strings live in one file, with whole sentences and named placeholders for Hindi.

## 10. QA acceptance checks

1. At 360px, no sideways scroll on any screen; client page shows business, title, price and new total within the first two phone screens, price within the first; phone number on one line.
2. Fast path: 3 fields and one button with an existing project (K11).
3. Each client state in 3.1 matches its words; no answer buttons on closed states.
4. Approve, decline and ask work with JavaScript off and keyboard only.
5. Double tap gives one approval and the confirmed state (K3).
6. K1, K5, K6 figures match on client page, Home, Project page and Statement.
7. Home opens on the unbilled figure, then true totals and goodwill; landing opens on the same idea.
8. Price and scope lock only after a confirmed scope or an approved extra; billed can be undone; drafts can be deleted.
9. Both themes pass section 8, with a visible focus ring on the bar; print uses light.
10. No inline style or script, no outside requests.
11. Set aside works with JavaScript off and keyboard only; no set-aside item shows PAKKA or NO; the dead link, notice and statement never show the typed name (dead link: no title or price either) or the reason.
