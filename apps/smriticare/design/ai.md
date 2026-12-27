# SmritiCare Stage 2: reading the slip

Extends `spec.md` (look: `screens/slip.html`): existing components, tokens and icons, forms work without script. `docs/task-ai.md` wins on behaviour. Braced values are filled in.

## Test banner (made-up readings on)

Notice at the top of **every** page, signed out and error pages included, and on every printout:
**"Test mode. Slip readings are made up, and no photo is sent anywhere."**
In the page flow (not fixed), wraps at 360px, cannot be closed. Print: bordered, black text, never hidden by print styles. Absent with a real provider.

## Notice (`/family/ai`, owner, Confirm page)

Family screen row: "Reading prescription photos: Off / On".

h1 **Let a computer read prescription photos?**

1. "When someone presses **Read this slip for me**, the whole photo goes to {company} in {country}, with any names or health details on it."
2. "It copies medicines, strengths, timings, durations, follow-up date and tests into a draft, to save you typing. It gives no advice."
3. "It makes mistakes. Nothing is saved until someone ticks each line."
4. "{company} keeps what we send: {retention}. Unsaved drafts are deleted here after 7 days; backup copies last longer."
5. "You can turn this off at any time. Photos already sent cannot be taken back."
6. "Up to {family_daily} reads a day for your family."

Unticked box: "Everyone whose slips we send has agreed, or I look after health decisions for them."
**Turn on** | *Not now* | *Privacy page*
Error: "! Tick the box to turn this on." Success: "Turned on." If they came from a photo offer, return to that person's upload.
Company or wording changed: note Notice "This has changed, so it is off until you agree again."

## Entry points (absent when unavailable)

1. First visit, step 3, above the fields: **Have the last prescription? Take a photo** (second button).
2. Empty medicines list: the same, beside **Add a medicine**.
3. JPEG/PNG prescription (report row, edit page, visit page, the photo list on the visit's wrap-up): quiet link **Read this slip**, or **Check the draft**.

Before opt-in, the owner's 1 and 2 open the notice; members see nothing. The upload reached from 1 or 2 adds the hint "A JPG or PNG photo can be read. A PDF is only kept."

Without a draft: the photo, "A computer will read this and may be wrong. The photo goes to {company}. It can take up to {timeout} seconds; press once.", **Read this slip for me**, *Type the medicines instead*.

## Waiting

On press: button "Reading...", disabled. Notice (`role="status"`, focused): "Reading the slip. This can take up to {timeout} seconds. You can type instead; if the read works, the draft is kept with this photo." After 10 seconds it begins "Still reading". The typing link stays active. No countdown or animation. Without script the page simply loads.
Opened again while running: "Still reading this slip." **Check again**, no read button.

## Confirm screen

Order: back link; h1 **Check against the slip**; "A computer read this photo and may be wrong. Tick only what matches."; unlinked slips add h2 "Tick only what they take now"; photo; unlinked only, "Who wrote this slip? (optional)" (Not known, the default; known doctors; Someone else, with a name box); medicine slips; follow-up and tests; buttons.

**Photo.** At 360px: above the rows, stays at the top while scrolling, at most 35% of screen height, in a focusable, labelled scroll box. *Make photo bigger* (script), *Open photo full size (new tab)*. Not fixed under 600px height or with zoomed text; rows then link *See the photo*. From 60rem, beside the rows. It never hides focused fields. Alt: "Prescription photo you added".

**Each medicine** is a Slip and `fieldset`, legend "Medicine 2 of 4":
- Name of medicine; Strength.
- When it is taken: Morning, Afternoon, Night; *Other* (text such as BD, exactly as read).
- **Units a day**, hint "Tablets, spoons or other doses in one day". Filled from the three boxes where possible, editable. Always visible here.
- How long (optional). Kept as "On the slip: 5 days"; nothing stops by itself.
- The choice below, if the name is on the list.
- Last, a 48px unticked checkbox: **This matches the slip. Save this medicine.** Its accessible description names the medicine. Typing or choosing never ticks it. No "tick all".

|Row case|Shows|
|---|---|
|Part the computer could not read|Empty field, "Check the slip". All three dose boxes and Other empty: one message for the group|
|Blank name|"Type the name to tick this." Script disables the box until typed; otherwise the server refuses|
|New, linked|"Starts {visit date}"|
|New, unlinked|Started on (optional). On a line that differs from the list, its hint is "Only if it is new, taken as well."|
|On the list, a part not read|Heading "Could not read the strength", "Could not read when it is taken" or "Could not read the strength or when it is taken". "Your list:" as a Dose strip, then the editable fields and the choices below. "Look at the slip. If it is the same as your list, leave this unticked."|
|Same as list, strength and dose both read|"Already on the list." Text only, no tick. "Slip says something else? *Change it on the medicine's page* (new tab)."|
|Stopped before|"Stopped on {date}. Ticking adds it again as new."|

**On the list, but different.** Heading "Dose differs from your list" (or "Strength differs from your list"). If only the way it is written differs, as BD against 1-0-1: "Written differently from your list". Under any of these: "Same dose? Leave this unticked." "Your list:" and "Read from slip:" as Dose strips or text. Legend "Which is it?", radios, none selected:
- "Change this one: {name} {strength}, {dose}" (one radio for **each** matching medicine)
- "It is new, taken as well"

Below: "On a change, anything left empty stays as on your list." If the dose boxes are empty but Units a day is typed, the new units are used. A new dose does not keep the old units.

Unlinked slips add, always visible, legend "If you are changing one, why is it different?", none selected: "The dose changed on" + Date (required) / "Our list was wrong".

Two lines with one name ask "Which is it?" too: "Another line on this slip has this name."

**Date refused** (linked slip). The row returns with everything kept and a new field **When did this change?** (Date), under the shared date-order message as its error. Hidden until then.

**Follow-up and tests** (linked only), each with its own unticked box:
- "Next visit on {date}, same doctor. Add it."
- Date unclear, past, not after this visit, or a visit with this doctor already planned then: show what was read, "Add as a follow-up", By when (required if ticked).
- "{test}", By when (required if ticked).

Above the buttons: "The computer found {n} medicines. Count them on the slip. If one is missing, add it by hand on the medicines list." ("1 medicine" for one; medicines list is a link, new tab.) Then "Only ticked lines are saved." **Save ticked** (primary) | *Delete this draft* (quiet; Confirm page "Delete this draft? Reading again uses another read.", danger **Delete draft**).

## When Save does not go through

Nothing is saved; every value, tick and choice stays. Error summary takes focus and links to each row.

|Case|Copy|
|---|---|
|Nothing ticked|"Tick at least one line to save."|
|Missing name / choice / date|"Type a name for Medicine 2." / "Choose what to do about Medicine 3." / "Add the date for Medicine 3."|
|Changed, not ticked (each such row, asked once)|"You changed Medicine 2 but did not tick it. Tick it, or save again to leave it out."|
|Two lines change one medicine|"Medicine 2 and Medicine 3 both change {name}. Change it from one line only."|
|Ticked, already the same as the list|"Medicine 2 is already on the list as written. Untick it."|
|A relative changed it meanwhile|"{who} changed {name} while you were checking. The list now says: {strength}, {dose}. Nothing was saved. Check your line, then save again."|
|Draft already saved or removed|"This draft was already saved or removed. Check the medicines list before adding anything." Below: what was typed, as text; link **Medicines list**; no Save button|
|Records full, or any other rule|The usual message from typed entry|
|Photo or person removed|The usual "gone" page|

The relative message sits on its row, with "Your list:" updated and the row's typed values unchanged.

**Saved** (focused status): "Saved 3 medicines, read from the photo and checked by you." ("1 medicine"; only follow-ups or tests: "Saved."). Go to the visit's wrap-up for a linked slip; otherwise the first-visit step while the first brief is unopened, else the medicines list. History lines say "read from a photo". Disable Save after one press (script).

**Wrap-up after a slip:** the medicine question reads "Any other change, or a medicine stopped?" The brief keeps its caution until it is answered.

## Limits and failures

Problem Notice (`role="alert"`, focused), photo kept, *Type the medicines*, *Back*.

|Case|Copy|Try again|A read used|
|---|---|---|---|
|Family limit|"Your family has used today's {family_daily} reads. Try tomorrow, or type them now."|No|No|
|Service limit|"Photo reading is used up for this month. Type them for now."|No|No|
|Busy (two reads running)|"Other slips are being read. Your photo was not sent. Try again in a minute."|Yes|No|
|Cannot open photo|"We could not open this photo. It was not sent."|No|No|
|Timeout|"Reading took too long. Nothing was added to the file."|Yes|Yes|
|Unavailable|"The reading service is not working just now. Nothing was added to the file."|Yes|Yes|
|Refused|"The reading service would not read this photo. Nothing was added to the file. Please type the medicines."|No|Yes|
|Bad answer|"The reading came back garbled, so we threw it away. Nothing was added to the file."|Yes|Yes|
|Unreadable or nothing found|"The computer could not make out any medicines. Try a flat, well-lit photo, or type them."|No|Yes|

Where a read was used, add "This used one of today's reads." *Try again* is a button that reads once more; refreshing the page never does.

## Turning off

On `/family/ai`: "On. Photos go to {company} only when someone presses the read button." Danger **Turn off**, one tap. Then: "Turned off. Unsaved drafts were deleted. Saved medicines stay. Photos already sent cannot be taken back."

## QA checks

- At 360px, keyboard only, script off: read, choose, tick, save; every error above is reachable from the summary; nothing arrives ticked or chosen.
- Banner shows on screen and in print preview in test mode, and not otherwise.
