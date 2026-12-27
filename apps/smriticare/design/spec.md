# SmritiCare: design spec

Scope: `docs/prd.md`. Look: `screens/`, `components.html`, `app.css`. Values: `tokens.css`. (`brief-mockup.html` shows the old look.) Where a mockup and `text/en.py` use different words, `text/en.py` wins, except the new Home words below. Routes and data: `docs/architecture.md`.

## 1. Point of view

**The day chart.** A white page where colour means the time of day: morning apricot, afternoon sky, night indigo, always in that order, always with an icon or a word.

- The next visit is one solid indigo panel. Nothing else on Home is as strong.
- No boxes around ordinary sections: space and hairlines. Quiet lilac blocks only for parts that open, side forms and second buttons.
- Icons are Lucide, from `icons.svg`, always beside a word. One typeface, Anek, kept with the app.
- Changed, Started, Stopped are dark tags with the word. No colour carries meaning alone.
- No capitals for emphasis, italics or letter-spacing; they do not carry into Hindi.
- No "Rx", letterhead or signature line. The brief must not pass for a prescription.

## 2. Structure

**Logged out:** Landing, Sample brief, Log in (Google), Finish sign-up, Join a family (Google), Privacy.
**Logged in:** bottom bar (left rail from 60rem), icon plus word:

- **Home**: one person at a time, plus anything overdue for the others.
- **Files**: one row per person. **Person's file** is a contents page of large rows with live lines ("8 taking now, 1 to buy soon"): Visits, Medicines, Questions, Reports, Details. No tabs; they do not fit 360px with large text.
- **Assistant**: Gemini-powered helper page (only sends data after agreement).
- **Family**: members, follow-ups, download, account, privacy, log out, delete.
- **Admin** (only for `ADMIN_EMAILS`): operator views and acting bar.

Inner screens have a named back link ("Back to Savitri's file"). Brief, wrap-up and First visit hide the bottom bar. Every page ends with a quiet centred footer line ("A Sharat Patnayakuni product"), hidden in print.

## 3. Flows

- **First use to brief (A17):** Landing > Log in (Google) > Finish sign-up > "Is a doctor's visit coming up?" > **I have a visit soon** (or *Look around first*) > First visit, 4 steps > Brief.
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
Mockups: `home`, `home-long` (25 medicines, 5 people), `home-none`, `home-empty`.

**Whose page.** One person at a time. First opening: the person with the nearest visit; after that, the person last looked at.
- 1 person: only the name as title. 2 or 3: a row of names. 4 or more: "Change person", which opens a list.
- Name shown: the first word of the name; the full name if two people share it. Never initials only.
- Beside another person's name: "1 overdue" (red), or "2 to do" when nothing is overdue. "Change person" carries the total overdue.
- **Overdue for others is never only a number.** Every person with something overdue gets their own red line under the panel: "रमेश: show sugar report to Dr Rao. Overdue since 8 Jan. Meera". Several things: "रमेश: 3 things overdue, oldest since 2 Jan". One line per person, all shown, however many people. A visit today or tomorrow, or a visit waiting for its wrap-up, gets such a line too, without red.

**The panel, first match wins:**
1. Visit today: "Today, 10:30 am", **Open the brief**, *After the visit*.
2. Visit date passed, no wrap-up: "After the visit", date, doctor, **After the visit**, *Open the visit*. The next visit follows as a calm panel with **Open the brief**. More than one: the latest in the panel, the others in To do.
3. Next visit: "In 2 days, 10:30 am", doctor, place, reason, **Open the brief**, *Open the visit*.
4. First brief not finished: "Your first brief is not ready yet.", **Finish your brief**.
5. No visit: calm panel "No visit planned", last visit if any, **Add a visit**.
6. No people: "Is a doctor's visit coming up?", **I have a visit soon**, *Add a person*.

**Order below:** overdue; Medicines now; To do (due in 7 days, buy soon, details missing); Since the last visit; Later visits. On a computer the last three are the right column. A section with nothing in it is left out.

**Medicines now.** "9 on the list. This is a list, not a reminder."
- None: "No medicines yet. Add them from the strips or prescription.", **Add a medicine**.
- Up to 10: all shown. 11 or more: 8 shown, then "Show 7 more medicines" (always the true number). 15 gives 7 more, 25 gives 17 more.
- **Never hidden, even if that makes more than 8:** started or changed since the last visit, and dose not recorded. The rest fill up in list order. Everything shown keeps list order.
- "Since the last visit" names every change, including stopped medicines, and the visit it counts from: the same visit the next brief counts from; with no next visit, the last completed one.
- No ticks, no "taken", no "now" or "next dose", no clock, no colour that changes with the hour.

### Doses: safety rules
|What is recorded|Shown as|
|---|---|
|Morning-afternoon-night amounts|Chart on Home, dose strip in lists, `1-0-1` on the brief|
|0 at one time|A dot, read aloud as "no dose". The key under the chart says so; the large strip writes "No dose"|
|½, 1½, ¼, 2½|Fractions, never "0.5". ½ alone is a half tablet shape on Home. Other decimals stay decimals|
|10, 12.5|The number, in full. More than 4 characters in any box: the whole pattern in words, no strip|
|If needed, weekly, every 8 hours, 5 ml, 1-1-1-1|"Other timing", in the family's own words, never forced into three boxes|
|Only an amount a day|"2 a day, time not recorded"|
|**Nothing**|Tag "**Dose not recorded**". Never a dot, 0, dash or empty space|
|Photo could not be read|Tag "Dose not read from the slip", boxes left empty|

A dose, strength or date never breaks across lines (`.nowrap`) and is never cut with dots. The app knows no units: "10 units" needs Other, or the unit in the strength.

### Files, Person details
Name; Year of birth, Blood group, Allergies ("Write 'None known' if there are none. If empty, the brief says 'Not recorded'."), Conditions, Emergency contact ("Not shown on the brief"), all optional. **Save**
When adding, two unticked boxes, both required:
- "This person is 18 or older."
- "They agreed that I can keep their health details here and share them with our family."

Errors: "SmritiCare is only for adults for now." / "Please ask them first, then tick the box." / "Your plan covers {n} people."

### Medicines
Mockups: `medicines`, `medicine`, `medicine-form`. One list "Taking now, 9": buy-soon rows first, with a tag and "an estimate"; then Stopped and Entered by mistake (closed). Row: name, strength, purpose, dose strip. The icons over the strips stay in view while scrolling. "Changed since {date}": strength changes as Was / Now, other changes as lines. **Add a medicine**. Empty: "No medicines yet. Add them from the strips or prescription."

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
7. Taking now: name, strength, dose, purpose (under the name), prescriber; "Changed" or "Started" tags. The "Prescribed by" column is left out when every row is empty. A dose whose pattern does not state units shows them: "after breakfast (0.5 a day)".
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

Every one, in its states, is in `components.html`; markup in `screens/src/_macros.html`; styles in `app.css`.

|Component|Class|Notes|
|---|---|---|
|Name bar, back|`cover`, `page-top`, `back`|Name bar hidden on a phone when there is a back link|
|Bottom bar, left rail|`bar`|Rail from 60rem; current is filled and has `aria-current`|
|Panel|`panel`, `panel-calm`|One per page, two only after a visit|
|People|`people`, `person`, `count`, `people-more`|See Home|
|Calendar leaf|`cal`, `cal-s`|Small one in lists of visits|
|Day chart, other timing|`day`, `other-doses`, `more-meds`|Home only|
|Dose strip|`strip`, `strip-big`|Lists; one medicine|
|Was and now|`was-now`|Strength changes only|
|Row|`row`, `tile`, `row-alert`, `row-soon`, `todo`|56px or more|
|Dose entry|`steps`, `step`, `step-btn`|Coloured boxes, plus and minus under the number; one under another at very large text|
|Choices|`choices`|Same, Changed, Stopped|
|Part|`details.slip.part`|Wrap-up|
|Button, field, tag, notice, error summary, photo picker, code box, copy box|unchanged names|Disabled is faded|
|Changed-meanwhile notice|`notice-problem`|Lists each changed field, now saved and typed. Form keeps what was typed|
|Steps|`progress`|Four bars and "Step 2 of 4"|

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

Anek (Latin variable, Devanagari 600), 136 KB together, licence beside it. Body 18px, smallest 16px, bar words 15px. Targets 48px, primary 56px.

Measured in a browser on every mockup, phone width, light and dark, all parts open: 934 texts, none under 4.5 to 1, lowest 5.7. `--edge` and the focus ring need 3 to 1. `--rule` is decorative. Theme follows the device; print is always light and black on white.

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

## 12. Every template

Layouts: **read** = `wrap` (40rem); **wide** = `wrap wrap-wide` with `cols`; **public** = no bar, centred. "Mock" = see `screens/`.

|Template|Layout|Components and states|
|---|---|---|
|`base`, `macros`|all|Name bar, bar or rail, saved notice; all macros|
|`home`|wide|Mock, 4 states; rules above|
|`medicines`|wide|Mock; empty: line and two buttons|
|`medicine`|read|Mock; stopped and entered-by-mistake tags; conflict notice; danger button in the closed part|
|`medicine_form`|read|Mock; duplicate question|
|`medicine_action`|read|Title, large strip of what is recorded, dose entry, fields, main button|
|`visit`, `visit_head`|read|Mock; cancel in a closed part|
|`visit_done`|read|`visit_head`, ok tag, photo rows, main button, copy box, "Before the visit"|
|`visits`|read|Rows with `cal cal-s`; "Coming up" and "Done"; waiting wrap-up has a soon tag|
|`visit_form`|read|Fields; doctor select and new doctor|
|`brief`|`wrap-brief`|Mock, and A4|
|`wrapup`|public|Mock; future date: one notice; conflict: both texts|
|`slip`, `slip_photo`|`wrap-slip`|Mock; photo stays in view beside or above|
|`slip_read`|read|Title, photo, soon notice, main button, type instead; busy and failed notices|
|`slip_discard`, `slip_gone`, `gone`|read|Title, text, typed words as `quote`, one or two buttons|
|`people`|read|Rows with `initial` and line; main button; full: notice|
|`person`|read|Allergy box, rows with tiles (calendar, pill, circle-question-mark, file-text, pencil); red delete link|
|`person_form`, `consent_person`|read|Fields, ticks|
|`people_full`, `error`|read|Title, text, one button|
|`person_delete`, `member_remove`, `family_delete`|read|Title, what is lost, type the name, danger button, quiet way back|
|`questions`|read|Field and button in `slip block`; list with hairlines; edit in a closed part; answered below|
|`reports`|read|Row per report with a tile by type (flask-conical, scan-line, heart-pulse, receipt, file-text); Open as small button; Download and Edit quiet|
|`report_form`|read|File field, fields, sending and failed states|
|`follow_ups`, `follow_up_form`|read|`todo` list: overdue, coming up, done (closed); add forms in closed parts|
|`doctors`, `doctor_form`|read|Rows with a stethoscope tile; fields, join question|
|`family`|read|Members with `initial`; invite in `slip block`; rows with tiles; log out|
|`invite_link`, `temp_password`, `recovery_code`|read|Title, warning, code or link box, copy button, status|
|`account`, `password`|read|Login name, fields, second button for a new code|
|`ai`|read|Title, facts, tick, main and second buttons; on, off and changed states|
|`welcome`|public|`hero`: headline and buttons beside `hero-art` holding a sample `sheet`; was/now sample; what it does not do; data|
|`signup`, `consent_text`|public|Mock|
|`login`, `recover`, `join`, `join_logged_in`, `join_unusable`, `goodbye`|public|Title, fields or text, one main button|
|`start`, `start_person`, `start_visit`, `start_medicines`, `start_question`|public|`progress` bars, title, fields; medicines use dose entry; Skip is quiet|
|`privacy`|public|Headings, text, plain table that stacks at large text|
