# VachanDesk Stage 2: drafting from their message

Extends `spec.md`: existing components and tokens, no icons, forms work without script. Braced values come from configuration.

## Notice (Settings)

Settings Row: "Drafting from client messages: Off / On". h1 **Let a computer draft extras from messages?**

1. "When you press **Make drafts**, the whole pasted message goes to {company} in {country}, including names or numbers in it, with that project's included and not-included lists."
2. "It drafts the wording and says whether each request looks extra. It can be wrong."
3. "It never sets a price and never sends anything to your client."
4. "{company} keeps what we send: {retention}. We keep the pasted text for 7 days."
5. "You can turn this off at any time. Text already sent cannot be taken back."
6. "Up to {workspace_daily} messages a day."

**Turn on** | *Not now* | *Privacy page*. Success: "Turned on."
Company or wording changed: "This has changed, so it is off until you agree again."

## Entry points (only when on)

- Project page: quiet button **Paste what they asked**, after **New extra**.
- New extra: quiet link under Project, "Paste what they asked for {project}". Script keeps it matched to the selection; hidden for "+ New project".

## Paste what they asked

Back "< {project}". h1 **Paste what they asked**. "For: {project}, {client}".
Field **Their message**, hint "Up to 3,000 characters. It goes to {company}." Character count (script), announced only near the limit. Primary **Make drafts**. *Write it myself*.
Both scope lists empty: "With nothing under included or not included, each result will say Not sure."
Errors: "! Paste their message first." / "! Keep it to 3,000 characters. Cut the parts that are not requests." Never cut text silently.

## Waiting

Button "Reading...", disabled. Banner (success style, `role="status"`, focused): "Reading their message. This can take up to 40 seconds." No animation.
Opened again while running: "Still reading their message." **Check again**.

## Drafts (`/pastes/<id>`)

Order:
1. "< {project}"
2. h1 **Check these drafts** (focused)
3. "A computer read their message and may be wrong. Nothing has been sent."
4. **Their message**: open `details`, line breaks kept, plain text. *Delete this text*; "Deleted by itself after 7 days."
5. "There may be more in their message." when flagged
6. One Chit per draft

From 960px, message left and drafts right; DOM order kept.

Chit order:
- "Draft 1 of 2" and title (h2)
- "Drafted by AI. Check every word."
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
Amount removed: "We left out an amount. Check their message."

## Draft form

The existing New extra form, "Add more" open. "Drafted by AI. Check every word.", verdict and line, "This was about their message, not your edits." Fields: Project, What's extra?, **Price (₹)** empty, Details, **Message to go with it** (hint "Your client gets this, then the title, price and link."), Extra days, Valid until, No charge. **Send**, *Save draft*. Back "< Their message" (project name once the text is gone). *Save draft* returns to the drafts, showing the typed price.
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

Then "This used one of today's messages.", the paste field prefilled (fresh form key), **Try again**, *Write it myself*. The raw message never goes into Details automatically.
Text gone: "Their message has been deleted. Your drafts are still here."

## Turning off

"On. A message goes to {company} only when you press Make drafts." Danger **Turn off**, one tap. Then: "Turned off. Pasted messages were deleted. Drafts stay; check them before sending. Text already sent cannot be taken back."

## Open point for the architect

The plan deletes `ai_drafts` on opt-out, stripping the warning and covering message from drafts that stay. Keep those rows until each draft is sent or deleted; the warning must remain.
