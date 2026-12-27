# VachanDesk design spec

Companion files: `tokens.css`, `app.css`, `icons.svg`, `fonts/` (all four copied unchanged to `app/static/`), `components.html` (every part in every state), `screens/*.html` with pictures in `screens/pictures/`, `build-order.md`. Earlier choices are in `directions/`. Scope is `../docs/prd.md`. Routes and data belong to `docs/architecture.md`; screens are named here, not addressed.

## 0. Point of view

**The Stack.** A job is a tower of money blocks. The agreed price is the dark block at the bottom; every extra stands on it. Colour says what has happened to the money, and only that:

| Block | Class | Means |
|---|---|---|
| dark | `block--base` | agreed price |
| coral | `block--yes` | said yes, not billed. On the client page: this extra |
| mint | `block--billed` | billed. As a banner or result: done |
| dashed outline | `block--wait` | waiting, in no total |
| pale with solid outline | `block--asked` | waiting, and the client asked something |
| pale | `block--free`, `block--off` | no charge; or closed and not counted |

Each also has its words, so colour is never the only sign. Red (`--no`) is for errors and things that cannot be undone, never for money.

**What we lead with** is the tally, not the approval link: money approved and not yet billed, each project's true total, and goodwill given away. The client page stays the best-made screen, but is not the sales pitch.

Voice: a friendly person, not a contract. Say "yes", "extra", "total". Avoid "hereby", "terms", "authorise", "client portal".

## 1. Navigation

Signed in: one menu list with icon and word: **Home**, **Clients**, **Settings**, **New extra**. On a phone it is fixed along the bottom; from 64rem it stands at the left. It is the same HTML in both places. **New extra** is the filled one. No hamburger.

Tree: Home / New extra / Extra page; Clients / Client page (freelancer view, titled with the client's name) / Project page / Statement; Settings.

Client link: no navigation, no sign-in, no promotion above the fold. One screen.

Back links are text at top left naming the parent ("Sharma website", with a left chevron).

## 2. Flows

**First sent extra:** Landing > Sign up > Recovery code > Business details > Home (empty) > New extra (with "New client" and "New project" opened inline) > Send sheet > WhatsApp > Extra page "Waiting".

**Fast path:** Home > New extra: Project, What's extra, Price, button **Send**. Four fields or fewer. Save freezes the wording, then the Send sheet opens. Two taps after typing.

**Client approves:** link > read the offer > type name > **Yes, go ahead** > confirmed state.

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
3. Offer: project title ("For: Sharma Foods website"); extra title (h1); details.
4. Two blocks: coral "This extra" (days and GST under the words, the largest figure on the page) standing on dark "Total so far"; a line; **"New total if you say yes"**; then "Delivery moves from 10 July to 13 July".
5. Question thread, if any.
6. Field **Your name**, hint "So there's no mix-up about who said yes." Primary **Yes, go ahead** (`btn--yes`, the strongest control on the page). Beneath: "You're saying yes to ₹4,000 (excluding GST)."
7. Secondary: **Ask a question**, **No, not this** (native `details`, work without JavaScript).
8. Honest line, then "VachanDesk keeps a written note of what was agreed. No account needed. No payment here."

If no date is set, omit the delivery row. If 0 days: "No change to delivery".

States (same page). Once answered or closed, a `.result` box takes the place of the status line, above the offer: icon, a small capital tag (`.stamp`), heading, words. Mint for a yes, pale for the rest. A page that is declined, expired, replaced or withdrawn has no tally, only `.price`. Controls are removed unless stated:

| State | Shows |
|---|---|
| Sent | as above |
| No charge | price "No charge", "Usually ₹3,000"; total row "Total stays ₹54,000"; button still "Yes, go ahead" |
| Approved (just now) | tag **PAKKA**; h2 "Done. It's confirmed."; "Approved by Neha Sharma on 24 June 2026, 4:12 pm IST"; "Keep this link. It will always show what you agreed." **Print or save** |
| Already answered (revisit or double tap) | same as Approved or Declined, heading "Already confirmed" or "Already answered"; no answer buttons |
| Declined | "You said no to this." reason quoted; "Changed your mind? Message {business}." |
| Expired | "This one has expired." "It was open until 30 June. Ask {business} to send it again." Details and price stay |
| Being replaced (new version not yet sent) | "{business} is updating this." No buttons |
| Replaced (new version sent) | "There's a newer version of this." Old price struck through with the word "Old". Primary button **See the newer version** |
| Withdrawn | "{business} took this one back." No buttons |
| Answer set aside (any link sent for it) | h1 "This link no longer works." then "An answer about this was set aside on {date}. The business says it wasn't from its client. If it was you, please ask whoever sent you this link." No title, price, names, stamp or buttons |
| Question waiting | thread shows "You asked" and "Waiting for a reply"; all actions remain |
| Answered | "{business} replied" above the actions |
| Empty name | "! Type your name so we know who said yes." focus moves to field |
| Save failed | "! That didn't go through. Nothing was recorded. Try again." |
| Not found | "This link doesn't work. Check you copied all of it, or ask the person who sent it." |

**Notice on a later version**, after an answer was set aside: a pale `.banner earlier` (`role="note"`, no icon, no "!") after the tally and thread, directly above **Your name**.

- Heading (bold text): "About an earlier answer"
- One line per set-aside answer, oldest first: "A yes to ₹4,000, given on 24 June 2026, has been set aside." Variants: "A no to ₹4,000, ...", "A yes at no charge, ...", "A no at no charge, ...".
- Then: "{business} says it wasn't from you. If it was, please talk to them before you answer."

Never the typed name or reason. It is part of what the client saw, so it stays on the page and its print after they answer. Once they have answered it is history: quiet text (no box), past tense, no instruction, under the same heading: "Before you answered, an earlier yes to ₹4,000, given on 24 June 2026, had been set aside. {business} said it wasn't from you." (likewise "no", and "at no charge"). The stored record does not change.

The totals on Approved show the figures as they were approved. Never show other extras, lists or the freelancer's notes.

Nothing is recorded by opening the page: approve, decline and question are form posts only.

### 3.2 Landing
1. Bar: VachanDesk, **Sign in**.
2. h1 "Know what you haven't billed yet." Sub: "Every 'one small change', priced, agreed and added up. See each project's true total, and what you gave away free." Primary **Start free**.
3. A sample tower, labelled "Example": two coral blocks (₹4,000 and ₹2,500), the dark ₹50,000 "Sharma Foods website", then "Now ₹56,500. ₹6,500 of it is not billed yet."

4. "Sound familiar?" three quotes: "Just one small change." "Can you add one more page?" "We never agreed to that."
5. "How it adds up": "Write the extra and its price." "Your client says yes from WhatsApp." "It joins the total, ready to bill." Beside each step, the block it makes: dashed, coral, coral on dark.
6. Plain: "A written record, not a contract. No invoices, no payments. Free for now." **Start free** again.

Never headline the approval link or claim nobody else does this.

### 3.3 Sign up, sign in, recovery
- Sign up: **Login name** (hint "What you'll type to sign in"), **Password** (hint "At least 8 characters", Show toggle), **Sign-up code** (only when open sign-up is off). Primary **Create my account**. Errors: "! That login name is taken. Try another." "! That code doesn't work. Check it with whoever gave it to you."
- Recovery code (shown once): code in large spaced figures, **Copy code**, checkbox **I've saved it somewhere safe**, primary **Continue**. Text "This is the only way back in if you forget your password."
- Business details: **Business name**, **Phone**, **GSTIN (optional)**, **Prices are** (radio: excluding GST / including GST), primary **Save and continue**.
- Sign in: **Login name**, **Password**; **Sign in**; link "Forgot password?". Error "! Login name or password isn't right."
- Recover: **Login name**, **Recovery code**, **New password**; **Set new password**; then shows a fresh code if the architect rotates it.

### 3.4 Home

Mockups: `home.html`, `home-empty.html`, `home-many.html` (long names, ₹1,23,45,678, a job with 12 extras).

Order, the same for phone, computer and screen reader:
1. h1 "Your tally". **The headline figure**, the largest thing on the screen: "₹1,57,550", "approved, not billed yet" ("agreed, not billed yet" when a noted extra is in it), "across 5 extras"; the noted part in small text.
2. Two facts: waiting amount with "4 waiting for a yes, 1 question" (the question count links to 3), and goodwill "in work you didn't charge for". Waiting money is never added to the headline.
3. **What cannot wait**, each its own short list, shown only when it has rows: money billed that should not be ("You billed ₹X...", with **Undo billed**); **Questions to answer** (name, title, the question, **Reply**); **Send these links again**; **Expires today or tomorrow** (links to the extra).
4. **The jobs**: one `ul.jobs`, one `li.job` per project with anything waiting or to bill. Head: name, client, "Now ₹X", "₹X more if they say yes". Then its tower, with **Mark billed** and **Nudge** on the blocks.
5. **Nothing to do on these**: up to 5 other projects with approved extras, largest difference first; **All clients**.
6. **Recently closed** (declined, expired, set aside) with **Send again**; the CSV link.

**Order of jobs:** a question (oldest first); an extra that expires today or tomorrow; links to send again; money to bill (largest first); only waiting (soonest expiry first). Ties: project id. A job is placed by its most urgent thing.

**Order in a tower,** top to bottom: question, waiting (soonest expiry first), to bill (largest first), billed (newest first), agreed price.

**Folding.** More than two of a kind fold into one block that opens in place (`details`) and shows count and sum. Billed: all of them, "5 billed extras, ₹1,06,500". Waiting and to bill: the first stays out, the rest fold, "3 more waiting", "4 more to bill". A question counts as waiting and comes first. So a tower on Home never has more than 6 blocks above its base. No-charge extras are not in Home towers. On the Project page only billed extras fold.

**How many jobs, on a computer.** The headline and lists 2 and 3 take the first two columns; jobs flow after them, left to right, into as many columns of at least 14.5rem as fit (4 at 1280px). Nothing scrolls sideways.

| Jobs | What you see |
|---|---|
| none | the headline words, **New extra**, and an example tower "How it stacks up" |
| 1 | the headline and one tower beside it |
| 5 | two towers beside the headline, three below |
| 6 to 30 | more rows of towers, each row on its own ground line, most urgent first |
| very long names | wrap above the tower and push only that tower's head up |

**On a phone** the same list runs down the page. The agreed price is a line in the job's head and the dark block is hidden, so a phone tower holds only the extras.

Set-aside answers are in no figure or tower. One with no later version sits in Recently closed for 30 days: title, client, status word **Set aside**, "Set aside on {date}", button **Send it again**. If it was billed, its warning is in list 3 until undone.

Each list shows 20 rows, then **Show all N**; that view pages 100 at a time with **Previous**, **Next** and **Show fewer**. Towers are built from the rows shown; the links for waiting and to bill stand under the jobs. When one is open, its folds are open too. Totals and counts always cover everything.

Empty (new): "₹0", "Nothing unbilled yet. Next time someone says 'just one small change', put a price on it." All billed: "₹0", "All billed. Nice." Hide empty sections and zero goodwill.
Success: "Marked as billed." with **Undo**; headline updates.

### 3.5 New extra
First, a quiet row (`.entry`) "Paste the client's message", left out until the drafting feature is built. Then the form. Order: **Project** (select grouped by client, last used preselected, last option "+ New project"), **What's extra?** (placeholder "e.g. One more landing page"), **Price (₹)** (`inputmode="decimal"`), primary **Send**. Then a closed `details` "Add more": **Details** (hint "What your client will read"), **Extra days** (default 0), **Valid until** (date, default +7), checkbox **No charge this time** (turns Price label into **Normal value (₹)**). Secondary **Save draft**.
Inline new project: **Client name**, **Contact person**, **Phone**, **Project title**, **Agreed price (₹)**. The four-field limit applies to an existing project.
Errors: "! Say what the extra is." "! Enter a price, like 4000 or 4000.50." "! Pick today or a later date."
Live preview line (JS, `aria-live="polite"` on blur): "New total: ₹58,000".

### 3.6 Send sheet (a page, not a modal)
"Ready to send" (title, price, "Locked: to change it, send a new version."). Primary **Send on WhatsApp**; secondary **Copy link** (becomes "Copied"; without JS, a selectable read-only field **Link**), **Email** (only if email exists). Link **Done**.

### 3.7 Extra page
Title, project, status word and dates on top. Then the offer as the client sees it, in the colour of its state (dashed, coral, mint or pale; "New total if they say yes"). An unanswered question with **Your reply** and **Send reply** comes before the offer. Main actions are buttons; the rarer ones (change, withdraw, delete, wrong person, set aside) are rows that open (`.choices`). Then the record and the timeline. From 64rem: offer left, the rest right. Actions by state:
- Draft: **Send**, **Edit**, **Delete draft** (confirm "Delete this draft?").
- Sent: **Nudge**, **Copy link**, **Change and resend**, **Withdraw** (confirm "Your client's link will say you took it back.").
- Approved: record block (name, time, exact wording), **Mark billed**; once billed, "Billed" with **Undo billed**. The approval record is never editable; billing is tracked separately. A billed note confirmed at a higher price shows "₹2,000 of this is already billed" and only the difference is unbilled; at a lower price "You billed ₹X more than agreed" and nothing is owed (same on Home, project, CSV). A billed note the client refused shows "You billed ₹X for this, and the client said no" with **Undo billed** and **Remove** until one is used.
- Sent, any state: **This link reached the wrong person** (confirm "Every link sent for this stops working for good. You get a fresh one to send.", on an answered item add "The answer still counts.", **Yes, cut off the links**). Then the send sheet with a fresh link for the same version and "The old links no longer work. Here is a fresh one to send." The client sees only "This link no longer works. Ask the business for a new one". After a restore, Home lists **Send these links again**. An older version whose link was cut shows "This link was cut off. It no longer works." After 20 fresh links: "This link was cut off. No more fresh links for this one." with **Make a new version** (scope: **Get a yes on the starting scope**).
- Declined, expired, withdrawn: **Make a new version**.

**Setting an answer aside** (approved or declined, extra or scope). Quiet button **This answer wasn't from my client**, after billing controls and above the cut-off button. It opens in place (the usual confirm `details`; a 400 returns with it open):

- "Use this only if someone else answered. It stops counting, and every link sent for it stops working."
- "It isn't hidden: the record stays, old links and the next version say it was set aside, and the statement lists it. You can't undo this."
- Field **Why wasn't it from your client?** (required, `maxlength="500"`), hint "Only you see this. For example: the link was forwarded to someone else." Error "! Write a short reason first."
- Button **Yes, set it aside** (`btn--danger`).

Then: banner "Set aside. It no longer counts." If a newer version was already sent, its send sheet instead: "Set aside. The old links no longer work. Here is a fresh one to send."

**Extra page, set aside:**
1. Status word **Set aside**, tag **SET ASIDE** (never PAKKA or NO). h2 "This answer is set aside. It doesn't count."
2. The offer, pale (its tally lines, if any, under the small heading "As it was sent": they are not the current total), then "The record": "Said yes: {name}, {date and time}" (a no: "Said no on {date and time}", plus their reason if given), the exact wording, "Set aside on {date}", "Your reason (only you see this)".
3. "Ask again?" with primary **Send it again** ("Same words and price, on a new link, open for 7 days.") and quiet **Change it first** ("Edit the words or price, then send."). No Mark billed, Nudge or Copy link.

Scope: **Send it again**; **Change it first** opens Edit project, only while unlocked. A newer version exists: show only **See the newer version**. A plan or version limit: the usual limit message.

"Send it again" opens the send sheet with the normal send message, not "I've updated". Timeline keeps "Approved: {title}" or "Declined: {title}" and adds "Set aside: {title}".

### 3.8 Clients
List: client name, contact, "2 projects", amount to bill. Primary **Add client**. Empty: "No clients yet. Add the one who keeps asking for more."
Client form: **Client name**, **Contact person**, **Phone**, **Email (optional)**; **Save client**. Error "! Enter a 10-digit mobile number."
Client page (freelancer): contact details, projects with current total, **New project**, **Edit**. Empty: "No projects yet."
Project form: **Project title**, **What's included**, **What's not included**, **Agreed price (₹)**, **Delivery date (optional)**; **Save project**.

### 3.9 Project page
Title, client; "True total" large, then "Agreed price" and "+ Approved extras (2)"; "Not billed yet: ₹6,500" on coral, "Goodwill given away: ₹3,000", "Delivery 15 July (was 10 July)". **New extra** (primary), **Statement**. Then the tower: waiting blocks, the line "True total counts from here down", to bill with **Mark billed**, billed (folded when more than two; each row has **Undo billed**), no charge, agreed price. Drafts and closed extras are plain rows under "Not in the total". "Scope" (included, not included). Timeline, newest first. Empty: "No extras yet. The total is just the agreed price."
Agreed price and scope are editable (**Edit project**) until the client confirms the scope or any extra is approved. After that those fields are read-only, with "Locked now that your client has said yes. Add an extra instead."
A set-aside extra stays in the list with status **Set aside** and counts in no figure. Setting aside the scope yes unlocks the project unless another yes stands.

**"Billed, then set aside" warning:** "You billed ₹4,000 for this, and that answer was set aside" (`.billing-note` with a warning icon) with **Undo billed**. Shows on Home (3.4), this project's row, the extra page (above the offer), and the CSV (amount 0.00, confirmation "Answer set aside"). On every later version's extra page, owner only: "You already billed ₹4,000 for this, on an answer that was set aside. Don't bill it twice." with the same button. If its note was billed first, the amount is only what was billed above the note. While such money is billed, the note is not offered as unbilled anywhere, and marking it billed is refused: "! Not marked. You already billed money for this, on an answer that was set aside. To bill it here instead, undo that billing first." A later yes offers only what goes beyond what was billed and ends the "Don't bill it twice" warning; instead it shows "₹4,000 of this is already billed" or "You billed ₹500 more than agreed". Billings on the same work are undone newest first; an older one shows no **Undo billed**, and a stale press answers "! Not undone. Undo the later billing first." with the link **See the later billing**. While Home has bills to check and nothing owed, the headline says "Nothing to bill now. Check the bills below." instead of "All billed. Nice.", and the project is not listed under "Nothing to do on these". After undo: "Billing undone. Nothing is owed for this, because the answer was set aside.", or "Billing undone. What you noted is back in the unbilled list.", or "Billing undone. The newer version is now in the unbilled list."

### 3.10 Settings
Business details form (3.3) with **Save**; "Plan: Free" with limits; **Download all my data** (one at a time); **Sign out**; **Delete workspace**: explains "All data goes and client links stop working.", field **Type your business name to confirm**, red **Delete everything**. Error "! That doesn't match."

### 3.11 Not found and error
"Nothing here." with **Go home** (signed in only). Server error: "Something broke on our side. Try again in a minute."


## 4. Statement (print)

Figures never wrap, on screen or paper; long titles wrap instead. A year is shown when it is not the current one or the two dates differ in year, and always on approved pages and statements. A plan limit reached on any form keeps what was typed and says which limit.

A4 portrait, black on white, one page for typical projects; more extras flow onto page 2 with the table head repeated. Order: business name, phone, GSTIN; "Statement of agreed work", date; client, project; included / not included; table **Extra | Approved by | When (IST) | Days | Amount** (no-charge rows read "No charge (value ₹3,000)"); tally (agreed, extras, **total**, goodwill, delivery); "Prices excluding GST."; honest line. Approved extras; then noted ones in their own table headed "Noted by {business}, not confirmed by link" (never "you": the client reads this). A confirmed scope shows who and when, else "Starting scope not confirmed by link". Screen has **Print**; `@media print` hides bar and buttons, keeps rows unbroken. Empty: "No approved extras yet."

**Last section**, only when it has rows, after the tally and notes: h2 "Answers set aside by {business}, not counted", line "{business} says these answers weren't from its client." Table **Extra | Answer | Amount | Answered | Set aside**; Answer reads "Said yes" or "Said no"; no-charge amount "No charge". No names, reasons, stamps or totals. Reflows like the tables above. A row leaves once a later version has a yes that stands; a later no does not remove it.

## 5. Components

See `components.html`; names are the classes in `app.css`. Every template, its layout, parts and states: section 11.

### 5.1 Block height

A bigger amount is never drawn smaller than a lesser one in the same tower. Blocks are not to exact scale: text needs room, so height goes in six steps. The server picks a class from the amount; there is no script and no inline style.

| Amount (₹) | Class |
|---|---|
| 0, or no charge | `step-0` |
| under 20,000 | `step-1` |
| under 1,00,000 | `step-2` |
| under 5,00,000 | `step-3` |
| under 25,00,000 | `step-4` |
| 25,00,000 and more | `step-5` |

- The same table for every block: extras, folds (by their sum), agreed price, and both blocks of an offer. A noted or part-billed extra uses its full price.
- Two amounts in one step are the same height. That is allowed; the figure tells them apart.
- It holds because text cannot stretch a block: the title takes two lines at most and the note one, or `block--two` with a one-line title and a two-line note. A cut title is whole on the extra page. Never add a line to a block without raising the floor of all steps.
- An open fold is taller than its step; that is the only exception. At very large text (tower under 11rem) nothing is cut and all floors rise together.
- Test: `step()` never goes down as the amount goes up.

## 6. Visual system

- Type: Familjen Grotesk, one file plus one for the rupee sign (OFL), weights 400 to 700, all figures the same width. Sizes 14, 16, 19, 24, 34; the headline 60 on a phone, 72 on a computer, smaller above 9 characters (`.long`). It has no Hindi letters: Hindi text uses the device font.
- Money: Indian grouping, paise only when non-zero, then two places (₹4,000; ₹4,000.50). Never wraps, never cut. Dates "24 June 2026"; times IST.
- Icons: Lucide (ISC), from `icons.svg`, always beside a word, `aria-hidden`. No icon inside a button whose text the script replaces (submit, copy, after a nudge).
- Space: 4 8 12 16 24 32 48. Corners: blocks 12, controls 10. No shadows.
- Widths: phone one column, 16px gutters. From 40rem towers stand side by side. From 64rem the menu is at the left and pages split in two. Forms stay 34rem wide.
- Motion: only the pressed move (1px) and the turning chevron.

## 7. Accessibility

- Semantic headings, `main`, lists, real tables on Statement. Skip link.
- Focus: 3px ring, offset 2px, ink on the page and the block's own text colour on blocks. A block's title link covers the block; its button sits above it. After a post, focus goes to the result heading or error summary.
- Targets 48px, small buttons in blocks 44px; inputs 16px or more (no iOS zoom). 200% text and 320px reflow.
- Status is always a word; errors have "!" and text; struck prices carry "Old".
- Tallies use a `dl`, so figures read with their labels.
- No inline style or script; scripts only enhance (copy, preview, sending state).

## 8. Contrast (light, dark)

| Pair | Needs | Light | Dark |
|---|---|---|---|
| ink-2 on page; on panel | 4.5 | 6.66; 5.94 | 8.49; 7.27 |
| on-block on tobill | 4.5 | 6.25 | 7.38 |
| on-block on billed | 4.5 | 10.49 | 8.38 |
| on-base on base | 4.5 | 10.38 | 5.37 |
| on-action on action | 4.5 | 10.38 | 13.40 |
| no on page; on no-wash | 4.5 | 7.83; 6.69 | 8.91; 7.72 |
| edge on page | 3 | 3.80 | 5.55 |

Run again if a token changes. `--rule` is decoration only.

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
9. Both themes pass section 8, with a visible focus ring on every block; print uses light.
10. No inline style or script, no outside requests.
11. Set aside works with JavaScript off and keyboard only; no set-aside item shows PAKKA or NO; the dead link, notice and statement never show the typed name (dead link: no title or price either) or the reason.
12. In every tower a bigger amount is at least as tall as a lesser one (5.1), at 320, 360 and 1280px and at 200% text.
13. Three billed extras show one block with their sum; opening it shows all three with **Undo billed**, without JavaScript.
14. Jobs on Home stand in the order of 3.4, in one list, with no sideways scroll at any width.

## 11. Templates

Layout: `paper` is the client page, `split` is two columns from 64rem, `read` is one narrow column, `page` is the full width.

| Template | Layout | Mockup file | Components used | States to cover |
| --- | --- | --- | --- | --- |
| _business.html | none | none, like settings.html (business details fieldset) | field, hint, check, field-error | empty, filled, invalid field errors, excluding or including GST |
| _macros.html | none | none, shared macros for all mockups | i, banner, banner--ok, banner--error, summary, field, hint, field-error, back, status, status--billed, status--open, status--noted, noted-mark, billing-note, tally, block, block--yes, block--billed, block--wait, block--asked, block--off, block--base, block--fold, step-0..step-5, stamp, confirm, btn, link-btn, one-button, offer, price, date, timeline | flash ok, flash billed undo, error summary, status badges, folded block, confirmation disclosure, offer body extra/scope/old/approved/open, timeline |
| _more.html | none | extra-new.html | more, field, hint, check, turn, i | collapsed, open when errors or details or no_charge set |
| _price.html | none | extra-new.html | field, for-charge, for-free, field-error, preview | charge mode, no_charge mode, empty, error, live preview |
| _project_select.html | none | extra-new.html | field, field-error | grouped projects, allow_new on or off, no projects, invalid |
| base.html | read or page | none, shared outer shell for all mockups | skip, has-dock, read, page, maker | signed_nav on or off, data-sending attr, width block; quiet centred maker footer hidden in print |
| client.html | paper | client-open.html, client-yes.html, client-no.html, client-expired.html, client-replaced.html | paper, from, monogram, phone, status, status--line, status--open, offer, offer-title, tally, block, block--yes, block--base, step-0..step-5, price, date, result, result--yes, stamp, yes-form, under, others, other, thread, said, reply, banner, banner--wait, banner--error, earlier, small-print | open, approved, declined, expired, updating, replaced (with or without newer link), withdrawn, own preview, notice, errors, thread, set_aside earlier/past, scope or extra |
| client_form.html | read | none, like signup.html (back link, h1, form) | back, summary, field, hint, field-error, btn, btn--primary | new client, edit client, validation errors |
| client_missing.html | read | none, like client-expired.html (single result card, no nav) | paper, result, i | missing token, cut link, set_aside_at gone |
| client_view.html | page | client.html | back, phone, more-link, jobs, job, job-head, job-name, job-who, job-now, job-more, job-agreed, tower, block, block--fold, block--base, step-0..step-5, empty, btn, btn--primary | with projects and towers, no projects empty state, optional phone and email |
| clients.html | read | clients.html | page-head, quiet, btn, btn--primary, rows, row, row-title, row-end, money, empty, more-link | populated list with and without unbilled totals, empty state |
| code.html | read | none, like signup.html (single recovery panel before continue form) | recovery, btn, check, field | display code, copy button (hidden without JS), saved checkbox |
| delete.html | read | none, like settings.html delete flow on read width | back, quiet, btn, btn--danger, summary, field, field-error | initial form, download link, validation errors |
| error.html | read | none, like client-expired.html (single result card) | result, btn, btn--primary | 404, 400/403/405/409/413/429/500, signed in (go home) or out |
| extra_edit.html | read | none, like extra-new.html (no project select or new-project fieldset, adds project subtitle) | back, quiet, banner, banner--wait, summary, extra-form, field, more, preview, btn, btn--primary | v1 draft edit, v2+ new version warning, errors |
| extra_new.html | read | extra-new.html | back, summary, extra-form, field, new-project, new-project--only, for-charge, for-free, preview, more, check, btn, more-link | existing projects, no projects (new-project--only), new project selected, no_charge checked, errors |
| goodbye.html | read | none, like client-expired.html (single panel, link back to welcome) | result, more-link | single deleted confirmation state |
| home.html | page | home.html, home-empty.html | home, home-top, headline, facts, first, rows, row, row-end, quote, money, soon, jobs, job, job-head, job-name, job-who, job-now, job-more, job-agreed, tower, block, block--asked, block--wait, block--yes, block--billed, block--base, block--fold, fold-rows, step-0..step-5, turn, home-below, more-link, jump, billing-note, noted-line, status | empty (home-empty), populated grouped towers, questions, expiring soon, resend, owed, overbilled, folded blocks, quiet projects, recently closed, pager show all |
| item.html | split | extra-question.html, extra-waiting.html, extra-yes.html, extra-set-aside.html | back, page-head, status-line, status, status--open, status--approved, status--billed, banner, banner--wait, banner--ok, banner--error, split, thread, said, reply, offer, tally, block, block--wait, block--yes, block--off, block--base, step-0..step-5, date, actions, actions--pair, choices, confirm, stamp, result, timeline, field, hint, billing-note, noted-line | draft, open, open with question, approved, billed, declined, expired, replaced, withdrawn, set_aside, noted, removed, link cut warning, refused/set_aside billing warnings, errors |
| landing.html | page | landing.html | bar, bar-in, wordmark, top-link, landing, landing-top, hero, lead, btn, btn--primary, btn--yes, example-tag, tower, block, block--yes, block--base, step-1, step-2, quotes, steps, small-print, more-link | single public landing page |
| login.html | read | none, like signup.html (login_name and password, forgot/new links) | back, summary, field, btn, btn--primary, more-link | initial, invalid login error, next_path hidden input |
| noted_new.html | read | none, like extra-new.html (no new-project fieldset, adds agreed_on and note fields, no live preview) | back, lead, summary, field, more, btn, btn--primary, empty | projects exist, no projects empty state, more open on errors, validation errors |
| owner.html | none | home.html (shell header and menu) | skip, bar, bar-in, wordmark, menu, new-extra, new-extra--wide, i, banner, banner--ok | active nav state, hide new-extra on form routes, wide-only class on share/statement |
| password.html | read | none, like signup.html (back link to settings, current and new password) | back, quiet, summary, field, btn, btn--primary | initial, wrong current or invalid new password errors |
| privacy.html | read | none, like signup.html (read width headings and definition list) | back, kept, quiet | with operator contact, without operator contact |
| project.html | split | project.html | back, page-head, quiet, split, split--tower, tower-side, headline, sums, notes, marked, date, actions, actions--pair, more-link, tower, block, block--wait, block--yes, block--billed, block--fold, block--base, counts-from, fold-rows, step-0..step-5, rows, row, row-end, status, timeline | empty extras, open/approved/billed/free/noted/folded blocks, refused/set_aside billing notes, scope confirmed or unconfirmed, locked or unlocked |
| project_form.html | read | none, like signup.html (back link, h1, form) | back, summary, field, banner, banner--wait, btn, btn--primary | new project, edit unlocked, edit locked (title only), validation errors |
| recover.html | read | none, like signup.html (login_name, recovery code, new password) | back, summary, field, btn, btn--primary | initial, mismatch or password validation errors |
| settings.html | settings | settings.html | settings, field, hint, check, field-error, meter, btn, btn--primary, btn--danger, choices, confirm, one-button, more-link | business form errors, code_password disclosure open on error, plan meters, data download, sign out, delete link |
| setup.html | read | none, like signup.html (h1, quiet lead, _business.html fields, sign out) | quiet, summary, field, hint, check, field-error, btn, btn--primary, one-button | initial onboarding, validation errors |
| share.html | read | share.html | back, offer, for, offer-title, price, quiet, banner, banner--wait, banner--error, status, btn, btn--primary, btn--yes, actions, actions--pair, field, message | open with link, nudge mode, no email, link lost, not open status |
| signup.html | read | signup.html | back, summary, field, hint, field-error, link-btn, btn, btn--primary, more-link | open signup, invite code required, hidden code carried over, show password toggle, errors |
| statement.html | page | statement.html | no-print, back, btn, btn--primary, sheet, sheet-business, pre, quiet, num, words, tally, sheet-tally, total | approved rows or empty, noted rows section, set_aside rows section, with or without GSTIN, scope confirmed or not, print layout |
| client_failed.html | paper | none, like client-expired.html (one error banner and one button) | banner, banner--error, btn, btn--primary | answer not saved, try again |
