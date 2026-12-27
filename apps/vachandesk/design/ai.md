# VachanDesk Stage 2: drafting from their message

Extends `spec.md`: existing components and tokens, no icons, forms work without script, no sideways scroll at 360 px. Braced values come from configuration.

## Notice (Settings)

Settings Row: "Drafting from client messages: Off / On". h1 **Let a computer draft extras from messages?**

1. "When you press **Make drafts**, the whole pasted message goes to {company} in {country}, including names or numbers in it, with that project's included and not-included lists."
2. "It drafts the wording and says whether each request looks extra. It can be wrong."
3. "It never sets a price and never sends anything to your client."
4. "{company} keeps what we send: {retention}"
5. "We delete the pasted text after 7 days. Copies can stay in our backups for up to {backup_days} more days."
6. "You can turn this off at any time. Text already sent cannot be taken back."
7. "Up to {workspace_daily} messages a day."

**Turn on** | *Not now* | *Privacy page*. Success: "Turned on."
Company, country, retention or wording changed: "This has changed, so it is off until you agree again."

## Trying-out mode (made-up output)

- Top of every AI page, plain `.banner--wait`: "Trying-out mode: these drafts are made up. Nothing leaves this computer."
- Notice: same h1; in place of points 1, 4 and 6, "No company gets your text. The drafts are made up, to show how it works."
- Each made-up draft says **Made up, not read by AI** wherever "Drafted by AI" would show: chit, draft form, lists. It stays after saving and after the settings change.

## Entry points (only when on)

- Home: quiet button **Paste what they asked** beside **New extra**, only if a project exists. On phones both sit in the bottom bar; labels may wrap.
- Project page: the same button after **New extra**.
- New extra: quiet link under Project, "Paste what they asked for {project}". Script keeps it matched to the selection; hidden for "+ New project".

## Whose message? (`/paste`, from Home)

Back "< Home". h1 **Whose message is it?** One ruled row per project, last used first: a full-width link with project and client. With only one project, skip this page.

## Paste what they asked

Back "< {project}". h1 **Paste what they asked**. "For: {project}, {client}".
Field **Their message**, hint "Up to 3,000 characters. It goes to {company}." (trying out: "Up to 3,000 characters."). Character count (script), announced only near the limit. Primary **Make drafts**, under it "This can take up to {timeout} seconds. Press once." *Write it myself*.
Errors: "! Paste their message first." / "! Keep it to 3,000 characters. Cut the parts that are not requests." Never cut text silently.

## Waiting

- On press the button says "Reading..." and is disabled. No animation.
- After 10 seconds (script), in a `role="status"` line: "Still reading, this can take up to {timeout} seconds".
- Without script the browser just loads; the line under the button has already said how long.
- Opened again while running: "Still reading their message." **Check again**.

## Drafts (`/pastes/<id>`)

Order:
1. "< {project}"
2. h1 **Check these drafts** (focused)
3. "A computer read their message and may be wrong. Nothing has been sent."
4. **Their message**: open `details`, line breaks kept, plain text. *Delete this text*; "Deleted by itself after 7 days. Backup copies can last {backup_days} days more."
5. "There may be more in their message." when flagged
6. One Chit per draft

From 960px, message left and drafts right; DOM order kept.

Chit order:
- "Draft 1 of 2" and title (h2)
- "Drafted by AI. Check every word." (until saved)
- Details
- **Price: not added** (never ₹0, never a suggestion)
- Verdict: plain text on a ruled line, not a Banner, Stamp or status colour
- "Message to go with it"
- **Add price and check** (accessible name includes the title)
- *Delete draft*, existing confirm

|Verdict|Heading|Below|
|---|---|---|
|extra|**Looks extra**|"Because your project says:" quoted line, labelled "Included" or "Not included"|
|included|**May already be included**|"Your included list says:" quoted line. "Delete the draft if so, or price it if this is more."|
|not sure|**Not sure: you decide**|"No line in your project's lists clearly covers this."|

"Not sure" is normal: same style as the others, no "!", no "failed". Quotes are our stored scope line in a `blockquote`.
Project with no included or not-included list: no verdict heading; instead "Add what's included to get an opinion on this", linking to the project. If the project is also locked, so nothing can be added, show only "This project has no list of what's included, so there is no opinion here."
Amount removed: "We left out an amount. Check their message."

## "Not checked yet"

The label clears only when a person saves the draft form (**Send** or *Save draft*). Opening it, turning AI off or time passing never clears it. Until then, lists (Home, Project page) and the extra page say "Drafted by AI, not checked yet", in words. Owner pages only.

## Draft form

The existing New extra form, "Add more" open. "Drafted by AI. Check every word.", verdict and line, "This was about their message, not your edits." Fields: Project, What's extra?, **Price (₹)** empty, Details, **Message to go with it** (up to 600 characters; hint "Your client gets this, then the title, price and link."), Extra days, Valid until, No charge. **Send**, *Save draft*. Back "< Their message" (project name once the text is gone). *Save draft* returns to the drafts, showing the typed price.
Do not autofocus Price; wording is read first. "! Add a price, or tick No charge this time." Error summary takes focus; values stay.
Send sheet shows the full outgoing message in a selectable read-only field. AI labels and verdicts never appear there or on client pages.

## Limits and failures

The text always stays. Banner (error, `role="alert"`, focused).

Refused before sending, on the paste form:

|Case|Copy|
|---|---|
|Daily|"! You've used today's {workspace_daily} messages. Try tomorrow, or write the extra yourself."|
|Monthly|"! Drafting is used up for this month. Write the extra yourself for now."|
|Busy|"! Others are being drafted. Nothing was sent. Try again in a minute."|
|Plan room|"! Your plan needs room for 5 more extras before drafting. Nothing was sent."|

After sending, on `/pastes/<id>`:

|Case|Copy|
|---|---|
|Timeout|"! That took too long. No drafts were made."|
|Unavailable, refused, bad answer|"! We couldn't draft this just now. No drafts were made."|
|No request found|"We found no request in this message. No drafts were made."|
|Drafts no longer fit the plan|"! Your plan has no room for these drafts. None were saved."|

Then "This used one of today's messages.", the paste field prefilled (fresh form key), **Try again**, *Write it myself*. The raw message never goes into Details automatically.
Text gone: "Their message has been deleted. Your drafts are still here."

## Turning off

"On. A message goes to {company} only when you press Make drafts." (trying out: "On, in trying-out mode.") Danger **Turn off**, one tap. Then: "Turned off. Pasted messages were deleted; backup copies can last {backup_days} days more. Drafts stay; check them before sending. Text already sent cannot be taken back."
