# SmritiCare: design spec

Scope: `docs/prd.md`. Look: `brief-mockup.html`. Values: `tokens.css`. Routes and data: `docs/architecture.md`.

## 1. Point of view

**White slips on a green file board, written on in ballpoint blue.** The app is the folder a family carries to the clinic.

- Slips are flat, square-cornered, full-width sheets. No shadows, floating cards, emoji or illustrations.
- One flourish: a torn lower edge, only on the next-visit slip, the brief and landing samples.
- A blue pen mark on the left edge plus a word means "this changed". Nothing else uses it.
- No capitals for emphasis, italics or letter-spacing; they do not carry into Hindi.
- No "Rx", letterhead or signature line. The brief must not pass for a prescription.

## 2. Structure

**Logged out:** Landing, Sample brief, Sign up, Recovery code, Log in, Reset with recovery code, Join a family, Privacy.
**Logged in:** bottom bar (left rail from 60rem), icon plus word:

- **Home**: what needs attention, all people.
- **Files**: one row per person. **Person's file** is a contents page of large rows with live lines ("8 taking now, 1 to buy soon"): Visits, Medicines, Questions, Reports, Details. No tabs; they do not fit 360px with large text.
- **Family**: members, follow-ups, download, password, privacy, log out, delete.

Inner screens have a named back link ("Back to Savitri's file"). Brief, wrap-up and First visit hide the bottom bar.

## 3. Flows

- **First use to brief (A17):** Landing > Sign up > Recovery code > "Is a doctor's visit coming up?" > **I have a visit soon** (or *Look around first*) > First visit, 4 steps > Brief.
- **At the clinic:** Home > **Open the brief**.
- **Wrap-up, fast (A15):** Home > **After the visit** > **Take a photo of the prescription** > **Save photo**.
- **Wrap-up, full:** same page; each part saves separately, so lost signal costs one part. Ends with *For next time*, then **Copy for WhatsApp**.
- **Sibling joins:** owner sends an invite link on WhatsApp; sibling fills one form and lands on Home, file already full.

## 4. Screens

Optional fields say "(optional)"; no asterisks. **Bold** is the primary action.

### Landing
1. **"Remember what the doctor said. Show what changed."** "SmritiCare keeps your parent's medicines, reports and doctor visits in one file for the whole family."
2. **Start your family's file**, *See a sample brief*, *Log in*.
3. *After the visit* slip: "Changed: Amlodipine 2.5 mg to 5 mg", "Rohan: book eye check, by 15 Jan". Caption: "Take a photo of the prescription before you leave. Add details later. Tell the family on WhatsApp."
4. *Next time* slip, torn edge, "What changed since the last visit". Caption: "Every medicine change you record, with dates, on one page for the doctor."
5. "What SmritiCare does not do": "It does not give medical advice or check your medicines." "It does not send alarms or reminders." "It needs internet. Save or print the page before you leave home."
6. "Your family's data": "Only people you invite can see your file, apart from the few who run the service. You can download it, or delete it, at any time. We do not sell it or show ads." *Privacy*.
7. "Free while we are new."

Slips are labelled "Example, not a real person". Sign-up closed: **Start with a sign-up code**, "New families need a code right now."

### Sample brief
The mockup, with a band inside the sheet, printed too: "Example, not a real person". Above: **Start your family's file**, *Print*. No login.

### Sign up
Your name; Family name; Login name ("Letters and numbers. You will type this to log in."); Password (*Show password*); Sign-up code (only when closed); consent. **Create our file**
Errors: "That login name is taken. Try another." / "This sign-up code did not work. Check it with the person who gave it to you."

### Recovery code
"Save this code now. If you forget your password, it is the only way back in. We cannot show it again." Large grouped characters, *Copy code*, *Print*. Box "I have saved this code". **Go on**

### Log in, reset
Login name, Password. **Log in**. Error: "Login name or password is not right." *Forgot password?*: "If you were invited, ask the person who runs your file to set a new password. If you run it, use your recovery code." Login name, Recovery code, New password. **Set new password**, then a new code. Error: "Those details did not match."
Session ended: "You have been logged out. Please log in again."

### Join a family
"{Meera} invited you to the {Kulkarni} family file." Your name, Login name, Password, consent. **Join the family**
Unusable: "This invite cannot be used. It may be old or already used. Ask for a new one." No family name shown.

### First visit
"Step 1 of 4". One step per screen, each saved by **Save and go on**.
1. **Who is the visit for?** Name, two confirmations (see Person details).
2. **When is it?** Doctor, Date, Time (optional).
3. **What medicines are they taking?** Name, Strength (optional), When it is taken; *Add another*, *Skip for now*. "Keep the strips in front of you."
4. **One thing to ask the doctor** (optional). **Make the brief**

The brief opens with a screen-only note: "Your first brief is ready. Add allergies, reports and more when you have time." Leaving midway: Home shows **Finish your brief**.

### Home
Order: After the visit (past, not wrapped up); next-visit slip; Follow-ups, overdue first; Buy soon; later visits.
- Next visit: "Mon 4 Jan, 11:30 am", person, doctor, place. **Open the brief**; on the day, also *After the visit*.
- Follow-up: "Overdue since 14 Jan. Book eye check. Rohan." *Done*
- Buy soon: "Metformin runs out 5 Jan." *Count again*
- Photo-only visit: "Dr Menon, 4 Jan: photo saved. *Add details* when you have time." Neutral, never red.
- Empty: "Nothing is due." *Add a visit*. No people: **I have a visit soon**, *Add a person*.

### Files, Person details
Name; Year of birth, Blood group, Allergies ("Write 'None known' if there are none. If empty, the brief says 'Not recorded'."), Conditions, Emergency contact ("Not shown on the brief"), all optional. **Save**
When adding, two unticked boxes, both required:
- "This person is 18 or older."
- "They agreed that I can keep their health details here and share them with our family."

Errors: "SmritiCare is only for adults for now." / "Please ask them first, then tick the box." / "Your plan covers {n} people."

### Medicines
Groups: Buy soon, Taking now, Stopped (closed). Row: name, strength, dose strip, purpose, run-out. **Add a medicine**. Empty: "No medicines yet. Add them from the strips or prescription."

**Add:** Name of medicine and Strength on one row; Morning, Afternoon, Night boxes side by side; behind *Not a daily pattern?* (a disclosure, open when it holds something or has an error): *Other* text ("If needed") and Units per day (filled from the pattern, editable); What it is for; Prescribed by; Started on; Tablets left and Counted on. Only name is required. **Save**, *Save and add another*

**Medicine page:** dose, run-out, history, four actions:
- *Dose or strength changed*: new values, Date, Reason, Changed by. "This will show on the next brief."
- *Stopped*: Date, Reason. **Mark as stopped**
- *Fix a typing mistake*: "Only if it was entered wrongly. It will not show as a change." History keeps it as a correction.
- *Count again*: one number, today's date filled. **Save count**

Run-out: "Runs out 5 Jan 2027. Enough up to 4 Jan. This is an estimate from the stock on 26 Dec; doses taken only when needed are not counted."

**Already on the list:** "Already on the list. Same medicine?" with a box "Add it as a second entry anyway". Same everywhere medicines are added. Undoing a stop when the name is already current asks too: **Undo the stop anyway**.
A medicine or doctor name with no letter or number: "Use at least one letter or number."

### Questions
"What do you want to ask?" **Add question**. Then Open, then Answered. Empty: "Add questions as you think of them. They go on the next brief."

### Reports
File ("PDF, JPG or PNG, up to 10 MB"), Title, Date on the report, Type (Blood test, Scan or X-ray, Heart test, Prescription, Hospital paper, Other). **Save report**. Row: title, date, type, visit; *Open*, *Download*. Empty: "No reports yet."
Errors: "This file is too big. The limit is 10 MB. Nothing was saved." / "We can only keep PDF, JPG or PNG files. Nothing was saved." / "Your family's storage is full." Other fields keep their values; "Please choose the file again."

### Visit
Doctor, Date; optional Specialty, Place, Time, Reason, What to tell the doctor ("New problems, readings at home"). **Save visit**
A typed new name beside a chosen doctor is an error. A name that matches a doctor with another specialty or place asks "Same doctor?": *Yes: name (specialty, place)* or *No, a different doctor*. It also asks when the known doctor has no specialty or place and one is typed now. When editing a visit that has medicine changes, under Date: "Medicine changes recorded with this visit move with it."
A visit that already happened cannot move to a future date: "This visit already happened. To book the next one, add a new visit." with **Add a visit**. A move that would put a medicine's history out of order: "Nothing was saved. {medicine} has another entry dated {date}…"
If the doctor was removed meanwhile, the form stays filled and says so. Any other record removed meanwhile: "Nothing was saved", with what was typed.
Before: details, *Add to calendar*, questions and report tick boxes under "Going on the brief", **Open the brief**, *After the visit*. After: prescription photo, wrap-up, then the earlier brief content.

**Add to calendar** (visits, follow-ups) downloads a file. "Your calendar app can remind you. If the date changes, add it again and delete the old one." Visit entry: "Visit: Dr Sudha Menon", place, time (all-day if none). No patient name, reason or medicines, because calendars show on lock screens. Follow-up entry: its task, all-day; "The task will show in your calendar."

### After the visit (wrap-up)

**State 1: "How did it go?"**
- **Take a photo of the prescription** (camera; first and largest)
- *Choose a photo or file*
- "No prescription? *Write what happened*"

Then: file name, **Save photo**, *Choose another*. Title, type and date fill themselves: "Prescription, Dr Sudha Menon, 4 Jan 2027". Sending: "Saving photo. Keep this page open." Hint: "Weak signal? Take it with your phone's camera and add it here later." Failure: "The photo was not saved. Try again, or add it later."

**State 2: "Photo saved. You can go now."**
Photo link, *Add another photo*. "Add details when you have time": rows in any order, each "Not added yet" or its summary.
1. **What the doctor said**: one large box.
2. **Medicine changes**: "Did any medicine change?" *No changes* / *Yes*. Yes lists current medicines as Same (default), Changed or Stopped, plus *Add a new medicine*. Dated to the visit. Until answered: "The next brief uses your medicine list. Add changes before the next visit."
3. **Answers to your questions**: a box each. "Leave empty to ask next time."
4. **What to do next**: What, Who, By when; *Add another*, *Add to calendar*.

Last, always open: **For next time**. "When is the next visit?" (Date, Time; same doctor filled, editable) and "One thing to ask then", all optional. **Save for next time**. Success: "Next brief started: 5 Apr, 1 question." *Add to calendar*. A question without a date joins the open list.

*Nothing more to add* clears the Home prompt; it does not answer row 2.

**State 3:** "Saved. Everyone in the family can see this." **Copy for WhatsApp**, *Edit*.

A camera photo and a chosen file are both kept. An answer someone else already saved is shown with their name; yours stays in the box; save again to replace theirs, or empty the box to keep it.
A dose typed on a row left *Same* or *Stopped* is asked about before anything is saved. Saving again without choosing asks again.
After a conflict, only what you changed is kept in the boxes; the rest shows the saved values.

Saving a photo or any row completes the visit; *For next time* alone does not. Empty: "Add a photo or write something first."

### Copy for WhatsApp
Read-only box, **Copy text**. "Once you send this, it is outside SmritiCare. Send it only to people who should see it." Success: "Copied. Now paste it in WhatsApp." Fallback: text is selected, "Press and hold the text, then choose Copy."

### Follow-ups
Overdue, Coming up, Done. What, who, date, visit; *Done* / *Undo*, *Add to calendar*. Owner left: "No one. Choose who." Empty: "Nothing to do."

### Family
Members with role ("Runs the file", "Member"). Owner only:
- **Invite someone**: "This link works once, for 7 days. Anyone who joins can see and change everything in this file." *Copy link*
- *Set a new password*: "Tell them the new password yourself."
- *Remove*: "Remove Rohan? He is logged out at once. What he added stays."

**Download everything**: "One file with all records and reports. Anyone who has it can read it, so keep it safe."

### Errors
Not found, including other families' data: "We cannot find that page." *Go to Home*. Server: "Something went wrong on our side. What you typed may not be saved. Please try again."

## 5. The brief

A 20-second read, same order everywhere:

1. **Who**: name, age (visit year minus birth year, "About 68"), birth year, blood group.
2. **Visit**: doctor, specialty, date, place, reason.
3. **Allergies**, boxed. Empty prints "Not recorded", never "None".
4. Conditions.
5. **What changed since the last visit**: the loudest heading. Last visit's date and doctor, then Stopped, Started, Changed items, newest first: old and new dose, date, reason.
6. What we want to tell you.
7. Taking now: name, strength, dose, purpose, prescriber; "Changed" or "Started" tags. The "For, and who prescribed it" column is left out when every row is empty. A dose whose pattern does not state units shows them: "after breakfast (0.5 a day)".
8. Our questions; print adds a dotted writing line each.
9. Reports we have with us (links on screen).
10. Footer: prepared when; not a prescription or medical advice; "Made with SmritiCare. See an example: {sample address}".

**Item 5 states**
- First visit (A4): "This is the first visit recorded. There is no earlier visit to compare with."
- None: "No medicine changes recorded since 12 Oct 2026."
- Last wrap-up's row 2 unanswered: "Medicine changes from the 12 Oct visit have not been added. This list may be out of date." On screen, print and text, above known changes.

Other empty sections are left out, except "No medicines recorded".

**Screen:** one column; from 44rem, 5 and 6 pair up, as do 8 and 9. Above: **Print or save as PDF**, *Copy for WhatsApp*, *Change what is in it*.
**Print:** A4, margins 11 by 13mm, 10pt body, 9pt smallest, pure black; photocopies stay readable. Overflow goes to page 2; never cut or shrink.
**WhatsApp:** layout in the mockup. Replace asterisks, underscores, tildes and backticks in user text with look-alikes; never drop a character.

### Wrap-up text (A16)

```
*Savitri Kulkarni: visit to Dr Sudha Menon*
Mon 4 Jan 2027, diabetes, Lakeside Clinic

*What the doctor said*
Sugar is better than last time. Bring the sugar diary next time.

*Medicine changes*
- Changed Metformin 500 mg: 1-0-1 to 1-1-1, 4 Jan 2027
- Stopped Calcium with D3 500 mg, 4 Jan 2027. Reason: course finished

*Answers to our questions*
Q: When is the next eye check due?
A: This month.

*What to do next*
- Rohan: book eye check, by 15 Jan 2027

*Next visit*
Mon 5 Apr 2027, 11:30 am, Dr Sudha Menon

Written by the family. Please follow the doctor's own prescription.
The prescription photo is saved in SmritiCare.
```

Medicine changes prints "No changes" or, if unanswered, "Not added yet". An empty first section prints "Not added yet". Other empty sections and the photo line drop out.

## 6. Components

|Component|States and notes|
|---|---|
|Cover bar|Wordmark, back link; white focus ring|
|Bottom bar|Current: bold, bar above, `aria-current`|
|Slip|Plain, torn|
|Contents row|One link, 56px minimum|
|Button|Primary, second (outline), quiet (underlined), danger; hover, focus, sending|
|Field|Label above, hint, error below; default, focus, error|
|Dose strip|Cells labelled Morning, Afternoon, Night; or free text|
|Stepper|Minus, number input, plus. Three in one row; minus and plus hidden when the row is narrow (number keyboard instead); one under another at very large text|
|Changed-meanwhile notice|"{Name} changed this after you opened it. Nothing was saved." Lists each changed field, now saved and typed. Form keeps what was typed; save again or leave|
|Change item|Pen mark plus verb|
|Tag|Changed, Started, Stopped, Overdue, Due today, Buy soon|
|Photo picker|Empty, chosen, sending, saved, failed|
|Step header|"Step 2 of 4", back|
|Notice|Saved (`role="status"`), problem (`role="alert"`), note|
|Error summary|Top of form, takes focus, links to fields|
|Confirm page|Full page, not a pop-up|

Every form works without script.

## 7. Consent and delete

{Braces} are for the operator. Needs legal review before launch.

**Consent (sign-up and join):**
> **Before you start**
> SmritiCare will store the health details your family adds: medicines, allergies, conditions, reports and visit notes. We use them only to run this file for your family.
> Everyone in your family's file can see and change all of it.
> It is stored in {country} by {operator}. The few people who run the service could technically reach it, and do so only to fix a problem or if the law requires it.
> We count how many families use the main steps. The counts never include names or health details.
> You can download it at any time. The person who runs the file can delete it all.
> SmritiCare does not give medical advice.

Unticked box: "I agree to SmritiCare storing and using these health details as described." *Read the full privacy page* (adds complaints contact, backups, how to withdraw). Error: "Please tick the box to go on."

**Delete family (owner):**
> **Delete the {Kulkarni} family file?**
> This removes {2} people, {14} medicines, {9} visits, {23} reports and every member's login. It cannot be undone.
> Copies in our backups are removed within {N} days.

*Download everything first*, *Keep our file*. "Type the family name to confirm", "Your password". Danger: **Delete everything for good**. Then, logged out: "Your family's file has been deleted."

## 8. Tokens and contrast

Device fonts with Devanagari fallbacks. Body 18px, smallest 16px, dose 21px. Targets 48px, primary 56px. Ratios calculated by hand; QA confirms with a tool. Need 4.5 for text, 3 for edges and focus.

|Pair|Light|Dark|
|---|---|---|
|ink on slip/board|16.5/12.7|13.6/15.6|
|ink-2 on slip/board|7.6/5.8|7.7/8.8|
|pen on slip/board|9.1/7.0|7.9/9.1|
|on-pen on pen|9.1|8.5|
|pen on pen-wash|7.7|7.0|
|alert on slip/alert-wash|7.8/6.6|7.9/7.7|
|on-alert on alert|7.8|9.1|
|soon on soon-wash|6.6|8.8|
|ok on ok-wash|5.7|8.3|
|cover-ink/cover-ink-2 on cover|10.0/6.6|11.7/9.0|
|edge on slip/board|4.5/3.5|4.7/5.4|

`--rule` is decorative. Theme follows the device; print is always light.

## 9. Accessibility and copy

- Skip link, one h1, landmarks, visible labels, logical DOM order.
- Focus stays clear of the bottom bar, which stops being fixed on short or zoomed screens.
- No swipe-only, hover-only or timed actions; reduced motion respected.
- Login fields allow paste and password managers.
- Dates "4 Jan 2027". Whole sentences with placeholders, never joined fragments. Allow 40% growth for Hindi.

## 10. QA checks

1. 360px and 200% text: no sideways scroll.
2. Mockup data prints on one A4 page, Android Chrome and desktop.
3. After 20 seconds, a stranger can name the allergy, reason and changes.
4. Photo-only wrap-up: three taps from Home, excluding the camera's own.
5. Unanswered medicine changes show the caution in all three formats.
6. Keyboard only: sign up, first visit, wrap-up, delete.
7. Every status reads in greyscale.

## 11. Open points

- **Last visit with whom?** The PRD means any doctor, so a knee visit hides earlier changes from the diabetes doctor. Suggest the last completed visit to the same doctor. Until decided, follow the PRD and name the visit compared with.
- **Same-day changes:** architect to define whether changes dated on the last visit's day count as "since".
- **Parents who cannot agree** (dementia, for example) are blocked by the required confirmation. Needs legal advice.
- **Sex** is not a field, though doctors expect "68, F".
- **Losing both password and recovery code** locks the owner out for good.
