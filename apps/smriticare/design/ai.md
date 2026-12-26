# SmritiCare Stage 2: reading the slip

Extends `spec.md`: existing components and tokens, no icons, forms work without script. Braced values come from configuration.

## Notice (`/family/ai`, owner, Confirm page)

Family screen row: "Reading prescription photos: Off / On".

h1 **Let a computer read prescription photos?**

1. "When someone presses **Read this slip for me**, the whole photo goes to {company} in {country}, with any names or health details on it."
2. "It copies medicines, strengths, timings, durations, follow-up date and tests into a draft. It gives no advice."
3. "It makes mistakes. Nothing is saved until someone ticks each line."
4. "{company} keeps what we send: {retention}. Unsaved drafts here are deleted after 7 days."
5. "You can turn this off at any time. Photos already sent cannot be taken back."
6. "Up to {family_daily} reads a day for your family."

Unticked box: "Everyone whose slips we send has agreed, or I look after health decisions for them."
**Turn on** | *Not now* | *Privacy page*
Error: "! Tick the box to turn this on." Success: "Turned on."
Company or wording changed: note Notice "This has changed, so it is off until you agree again."

## Three entry points (absent when unavailable)

1. First visit, step 3, above the fields: **Have the last prescription? Take a photo** (second button).
2. Empty medicines list: the same, beside **Add a medicine**.
3. JPEG/PNG prescription (report row, edit page, visit page): quiet link **Read this slip**, or **Check the draft**.

Before opt-in, the owner's 1 and 2 open the notice; members see nothing.

Without a draft, show the photo, "A computer will read this and may be wrong. The photo goes to {company}.", **Read this slip for me**, *Type the medicines instead*.

## Waiting

Button: "Reading...", disabled. Note Notice (`role="status"`, focused): "Reading the slip. This can take up to 40 seconds. You can type instead; if the read works, the draft is kept with this photo."
The typing link stays active. No countdown or animation.
Opened again while running: "Still reading this slip." **Check again**, no read button.

## Confirm screen

Order: back link; h1 **Check against the slip**; "A computer read this photo and may be wrong. Tick only what matches."; unlinked slips add h2 "Tick only what they take now"; photo; unlinked only, "Who wrote this slip? (optional)" (Not known, known doctors, Someone else); medicine slips; follow-up and tests; buttons.

**Photo.** At 360px: above the rows, fixed at the top while scrolling, at most 35% of screen height, in a focusable, labelled scroll box. *Make photo bigger* (script), *Open photo full size (new tab)*. Not fixed under 600px height or with zoomed text; rows then link *See the photo*. From 60rem, beside the rows. It never hides focused fields. Alt: "Prescription photo you added".

**Each medicine** is a Slip and `fieldset`, legend "Medicine 2 of 4":
- Name of medicine; Strength; When it is taken (as read, never expanded); How long (optional).
- Last, a 48px unticked checkbox: **This matches the slip. Save this medicine.** Its accessible description names the medicine. No "tick all".

|Row case|Shows|
|---|---|
|Blank value|Empty field, "Check the slip"|
|Blank name|"Type the name to tick this." Script disables the box until typed; otherwise the server refuses|
|New, linked|"Starts {visit date}"|
|New, unlinked|Started on (optional)|
|Same as list|"Already on the list." Text only, no tick|
|Stopped before|"Stopped on {date}. Ticking adds it again as new."|

**Differs.** Heading "Dose differs from your list" (or "Strength differs"). "Your list:" and "Read from slip:" as Dose strips or text. Radios, none selected: "Change the one on the list" / "It is new. They take both."
On a change, blank fields say "Left empty, your list's value stays."
Unlinked, a change also needs "The dose changed on" (Date) or "Our list was wrong".

**Follow-up and tests** (linked only), each with its own tick:
- "Next visit on {date}, same doctor. Add it." A past or unclear date offers a follow-up with By when.
- "{test}", By when (required if ticked).

**Save ticked** (primary) | *Delete this draft* (quiet; Confirm page "Delete this draft? Reading again uses another read.", danger **Delete draft**). Above: "Only ticked lines are saved."

## Errors and results

Error summary takes focus; values and ticks stay. "Tick at least one line to save." / "Type a name for Medicine 2." / "Choose what to do about Medicine 3." / "Add the date for Medicine 3."

Success (focused status): "Saved {n} medicines, read from the photo and checked by you." Return to where they started. Disable Save after one press.
Draft gone (409): "This draft was already saved or removed. Check the medicines list before adding anything."

## Limits and failures

Problem Notice (`role="alert"`, focused), photo kept, **Type the medicines**, *Back*.

|Case|Copy|
|---|---|
|Family limit|"Your family has used today's {family_daily} reads. Try tomorrow, or type them now."|
|Service limit|"Photo reading is used up for this month. Type them for now."|
|Busy|"Other slips are being read. Nothing was sent. Try again in a minute."|
|Timeout|"Reading took too long. Nothing was added to the file."|
|Unavailable, refused, bad answer|"The slip could not be read just now. Nothing was added to the file."|
|Cannot open photo|"We could not open this photo. Nothing was sent."|
|Unreadable or nothing found|"The computer could not make out any medicines. Try a flat, well-lit photo, or type them."|

Busy, timeout and unavailable offer *Try again*. Timeout, failure and unreadable add "This used one of today's reads."

## Turning off

On `/family/ai`: "On. Photos go to {company} only when someone presses the read button." Danger **Turn off**, one tap. Then: "Turned off. Unsaved drafts were deleted. Saved medicines stay. Photos already sent cannot be taken back."
