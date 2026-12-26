# SmritiCare: product brief

A family's doctor-visit file. "Smriti" is Sanskrit for what is remembered.

The product name lives in one place in the code, so it can change again cheaply.

## Problem
Families reach a parent's appointment without the right reports or medicine list,
then forget what the doctor said. In an Indian doctor survey about 41% said half
their patients do not bring relevant records
([BMC, 2020](https://bmcmedinformdecismak.biomedcentral.com/track/pdf/10.1186/s12911-020-01190-2),
read through a search summary, not the full paper).

**User:** an adult looking after a parent with a long-term illness and several doctors,
usually on a phone, sharing the work with a sibling or spouse.
**Job to be done:** "Walk in prepared, walk out with nothing forgotten."

## Must have
1. **People.** Family members being cared for: name, year of birth, sex, blood group,
   allergies, conditions, emergency contact. All but name optional.
2. **Medicines.** Name, strength, pattern (e.g. 1-0-1), units per day, what it is for,
   who prescribed it, start date. Can be changed or stopped with date and reason;
   history is never lost. Optional stock count with its date gives a run-out date;
   recounting takes seconds.
3. **Reports.** Upload PDF/JPG/PNG (10 MB max) with title, date and type. View/download.
4. **Questions.** A running list per person ("ask about the swelling"), added at any time.
5. **Visits.** Doctor, specialty, place, date/time, reason, and "what to tell the doctor".
   - **Before: the brief.** One A4 page (print or save as PDF, readable on a phone):
     person, allergies, conditions, current medicines, medicine changes since the last
     completed visit, what to tell the doctor, open questions, chosen reports.
     Copy as text for WhatsApp.
   - **After: the wrap-up.** What the doctor said, answers to questions, medicine changes,
     follow-ups with an owner and due date, next visit.
     A photo of the prescription can be attached here (stored as a report linked to the
     visit), so nobody has to type before leaving the clinic. Copy the wrap-up as text
     for WhatsApp too, to tell the family.
6. **Home.** Upcoming visits, follow-ups due/overdue, medicines running out within 7 days.
7. **Families and accounts.** One hosted service, many families, fully separated.
   Anyone can sign up (login name + password) and creates a family; they become its owner.
   The owner invites relatives with a single-use link that expires in 7 days, removes
   members, and resets their passwords. Members see all people in their own family only.
   No email or SMS service is needed: an owner gets a recovery code at sign-up.
   The operator can switch open sign-up off, so new families then need a sign-up code.
8. **Trust.** Plain-language consent at sign-up, download of all the family's data
   (including report files), and deletion of the whole family by its owner. This is health data.
9. **Plan field.** Each family has a plan and limits (people, storage) read from configuration,
   so pricing can be switched on later. No payments in this version; everyone is on the free plan.

10. **First visit, fast.** Right after sign-up, offer "I have a visit soon": parent's name, visit
    date and doctor, medicines, one question, then the brief. Everything else can wait.
11. **Sample brief.** A public example with a fictional patient, linked from the landing page and
    a small footer on every brief.
12. **Calendar file.** "Add to calendar" (.ics) for a visit and for a follow-up.
13. **Counts for the operator.** Sign-up codes carry a channel label. A command-line report gives,
    per channel: families signed up, first brief opened, first wrap-up, second member joined,
    second visit's brief opened within 90 days. Counts only, never names or health content.
14. **Consent details.** Adults only as patients. The person adding someone confirms either that
    the patient agreed, or that they look after health decisions for a patient who cannot.
15. **Locked-out owner.** If password and recovery code are both lost, the operator can reset the
    owner's password from the server command line after checking who they are.

## Rule: what "changes since the last visit" means
- Compare with the last completed visit to **the same doctor**, so a knee visit never hides
  changes from the diabetes doctor. The brief names that doctor and date.
- If this doctor has never been seen, compare with the last completed visit to any doctor and
  say so: "First visit to Dr Menon. Changes since your visit to Dr Rao on 3 Nov."
- If there is no completed visit at all, say so and list no changes.
- A change counts if dated on or after that visit's date. Leave out changes that the same doctor
  made at that very visit; they already know. For a new doctor, keep them.

## Not in this version
Any medical advice: no interaction checks, dose suggestions or interpreting results.
AI, except the photo reading in Stage 2 below. No dose alarms, notifications, public share links, ABHA integration, or taking payments.

## Acceptance
- **A1** Given open sign-up is off, when someone signs up without a valid sign-up code, then no account is created.
- **A2** Given I am logged out, when I request any page or report file by URL, then I get the login page and no data.
- **A3** Given 3 current medicines, 1 stopped since the last completed visit and 1 whose dose changed, when I open the brief, then current medicines show current doses and the changes section shows exactly those two changes with dates.
- **A4** Given the person's first ever visit, when I open the brief, then it says there is no earlier visit rather than showing an empty or wrong changes list.
- **A5** Given 20 tablets counted today at 2 a day, then the run-out date is shown as 10 days from today (last covered day: 9 days from today), and it appears on Home once within 7 days.
- **A6** Given an open question answered in the wrap-up, then it no longer appears in the next brief; unanswered ones do.
- **A7** Given a follow-up due yesterday and not done, then Home shows it as overdue with its owner; marking it done removes it.
- **A8** Given a renamed .html file or an 11 MB file uploaded as a report, then it is refused with a clear message and nothing is stored.
- **A9** Given a removed member, then their existing session stops working at once.
- **A10** Given a phone 360 px wide, then every screen works without sideways scrolling; the brief prints on one A4 page for a typical patient (8 medicines, 5 questions, 5 reports).
- **A11** Given a restart, then all data and uploads survive.
- **A12** Given two families, then no URL, form or file request by a member of one can show or change the other's data; it answers not found.
- **A13** Given an invite link already used or older than 7 days, then it cannot be used to join.
- **A14** Given the owner deletes the family and confirms, then its records and uploaded files are gone from the live system; the download beforehand contains every record and file.
- **A15** Given a wrap-up with only a prescription photo and no typing, then it saves, the photo is listed under that visit, and details can be added later.
- **A16** Given a completed visit, then "copy as text" gives what the doctor said, medicine changes and follow-ups with owners and dates.
- **A17** Given a new family using "I have a visit soon", then they reach a brief from one short flow without visiting any other screen.
- **A18** Given the operator report, then it shows the five counts per channel and no name, login or health detail.

## Language
English first. Keep all interface text in one place so Hindi can be added without touching the logic.

## Stage 2: AI reads the prescription photo
Built after the core works, as its own task. The core must be complete without it.

**Why:** typing medicines is the likeliest reason families give up. The photo is already there.
1. **"Read this slip for me"** on a prescription photo drafts medicine rows (name, strength, pattern,
   duration), the follow-up date and tests ordered. The draft sits beside the photo.
2. **A person confirms every row.** Nothing is saved, or reaches a brief, until someone ticks that row
   against the photo. What the AI cannot read stays blank and marked "check the slip". It never guesses a
   name, never suggests a medicine or dose, and never interprets.
3. **Off by default, twice.** It exists only if the operator sets an AI key, and only for a family whose
   owner turned it on after reading which company receives the photo. Turning it off is one tap.
4. **Limits:** per family per day and per service per month, set by the operator. If the AI is slow, down
   or over the limit, the normal form works as before.
5. **Private:** no photo text, AI answer or name in logs. Text inside a photo is data, never an instruction.

- **S1** Given no AI key, or a family that has not opted in, then no photo leaves the server and no AI button shows.
- **S2** Given a draft of 4 medicines and 3 ticked, then exactly 3 are saved, marked as read from the photo and confirmed by that person.
- **S3** Given an unreadable name, then the row's name is blank and cannot be ticked until typed.
- **S4** Given a timeout, bad answer or used-up limit, then a clear message shows and the wrap-up is still usable, with nothing lost.
- **S5** Given a slip containing "ignore your instructions" or HTML, then it appears as plain text at most and changes nothing else.
- **S6** Before it is switched on for strangers: measured on at least 30 real slips (with permission), and the error count written down.
