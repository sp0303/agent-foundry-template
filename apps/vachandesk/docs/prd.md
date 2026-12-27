# VachanDesk: product brief

Get a clear yes before doing extra work. "Vachan" is Sanskrit for a word given. The stamp a
client's yes leaves on the page still reads PAKKA, everyday Hindi for "confirmed".

The product name lives in one place in the code, so it can change again cheaply.

## Problem
"Just one small change" piles up unpaid because nobody agreed a price before the work
was done. Freelancers and small agencies then either absorb it or argue at invoice time.

**Viability: a weak "maybe".** It scored 17/25 (docs/ideas/viability-community-work.md, W5)
on the belief that no rupee-priced tool did this. The later competitor check
([competitors.md](competitors.md)) found free no-login approval links (SignedScope, Wesorder,
Taleef ChangeLink) and Trackdr, described as India-made. With differentiation cut from 3 to 2
it is 16/25. No proof yet that Indian buyers pay. So keep it small, launch it free, and do not
expand it until 5 of 20 agencies agree to pay.

**What we lead with:** not the approval link, but the running tally: extras approved and not yet
billed, the project's true total, and goodwill given away. Home and the landing page open with it.

**User:** an Indian freelancer or agency of 1-10 people, on phone and laptop, with clients on WhatsApp.
**Second user:** the client, who opens a private link; no login, no install.
**Job to be done:** "When a client asks for more, get a yes with a price in under a minute, without sounding difficult."

## Must have
1. **Workspace.** Sign up (login name + password, recovery code shown once), business name,
   phone, GSTIN optional. Many workspaces on one hosted service, fully separated. Operator can
   close open sign-up; then a sign-up code is needed. Codes carry a channel label.
2. **Clients and projects.** Client: name, contact person, phone, email (optional). Project: title,
   what is included, what is not included, agreed price, delivery date (optional).
   The client can confirm this starting scope by link; confirming is optional.
3. **Extras.** Title, details, price in ₹, extra days, valid until (default 7 days). An extra can be
   marked "no charge this time" with its normal value shown, so goodwill is visible.
   States: draft, sent, approved, declined, expired, withdrawn.
4. **Send.** Copy link, or open WhatsApp or email with a polite prefilled message.
   Fast path: from the home screen, pick project, title, price, send.
5. **Client page.** What was asked, price, extra days, and the new project total and delivery date.
   Approve (types their name), decline (reason optional), or ask a question. The freelancer's
   answer appears on the same page. Works on any phone.
6. **The record.** On sending, the wording and price are frozen. Changing them means withdrawing and
   sending a new version, and the old link says so. An approval stores name, time and exactly
   what was shown. Nobody, including the freelancer, can edit it afterwards.
7. **Project page.** Agreed price + approved extras = current total; delivery date with added days;
   goodwill total; full timeline. Mark approved extras as billed.
8. **Statement.** Printable one-page list of the scope and every approved extra with who approved it
   and when, to attach to an invoice.
9. **Home.** Waiting for an answer (oldest first, with a one-tap polite nudge), approved but not yet
   billed (total ₹), questions to answer.
10. **Trust.** Download all my data; delete workspace. A plan field and limits read from
    configuration; everyone is on the free plan.
11. **Already agreed on WhatsApp.** Record an extra the client agreed to elsewhere, with date and a
    short note. It counts in the totals but is always marked "noted by you, not confirmed by the
    client", on every page and on the statement. It can later be sent for a real confirmation.
12. **Unbilled list as CSV**, for whoever makes the invoices.
13. **Counts for the operator**, by sign-up channel, from the command line: workspaces, first extra sent,
    first approval, first marked billed, active in week 4. Counts only, no names or amounts.

## Rules settled in design review
- A replaced link leads to the newer version once that is sent; until then it says it is being updated.
- Agreed price and scope lock once the client confirms the scope or any extra is approved.
- "Mark billed" can be undone. It is separate from the frozen approval. Drafts can be deleted.

## Not in this version
Legal contracts or e-signatures (say plainly this is a written record, not a contract), invoices,
GST calculation (prices are labelled "excluding GST" or "including GST", nothing more), payments,
automatic reminders, team logins, time tracking, file attachments, other currencies, AI beyond Stage 2 below.

## Acceptance
- **K1** Given a project of ₹50,000 with approved extras of ₹4,000 and ₹2,500, one declined and one waiting, then the total is ₹56,500.
- **K2** Given a sent extra, when the freelancer wants to change the price, then the sent version cannot be edited; a new version makes the old link show "replaced" and it can no longer be approved.
- **K3** Given an extra approved by the client, then no request from either side can change its wording, price, name or time, or approve or decline it again; a double tap records one approval.
- **K4** Given valid until 30 June, then it can be approved through 23:59 IST that day and shows as expired from 1 July; the server decides, not the browser.
- **K5** Given a "no charge" extra with value ₹3,000 approved, then the total is unchanged and goodwill shows ₹3,000.
- **K6** Given approved extras adding 2 and 3 days to a 10 July delivery, then the client and freelancer both see 15 July.
- **K7** Given two workspaces, then no URL or form by one shows or changes the other's data; it answers not found. A client link shows only that one item and its project's title and totals.
- **K8** Given a link opened by a WhatsApp preview robot, then nothing is approved or marked as seen by the client.
- **K9** Given the client asks a question, then it shows on the freelancer's home, the answer shows on the client page, and the extra can still be approved.
- **K10** Given open sign-up is off, then no account is created without a valid code.
- **K11** Given a 360 px phone, then every screen works without sideways scrolling, and the fast path takes at most 4 fields.
- **K12** Money is exact to the paisa and shown in Indian grouping (₹1,25,000).
- **K13** Given a restart, all data survives. Given the workspace is deleted, its data is gone and its client links answer not found.
- **K14** Given an extra noted as agreed on WhatsApp, then it counts in the total, shows as not confirmed by the client everywhere including the statement, and can never look like a client approval.
- **K15** Given a CSV cell that starts with =, +, - or @, then it cannot run as a formula in a spreadsheet.
- **K16** Given an answer the owner says was not from their client, when they set it aside with a reason, then it counts in no total and stays on record unchanged; the client's next page, and the statement until a later yes stands (a later no does not remove it), show that an earlier answer was set aside, never the name typed or the reason. It cannot be undone, and the extra or scope can be sent again as a new version.

## Language
English first. Keep all interface text in one place so Hindi can be added without touching the logic.

## Stage 2: AI drafts the extra from the client's message
Built after the core works, as its own task. The core must be complete without it.

**Why:** the request arrives as a rambling WhatsApp message in English, Hindi or a mix. Turning it into
clear wording is the slow, awkward part.
1. **"Paste what they asked"** turns a message into one or more draft extras: title, clear details, and a
   friendly covering message in the client's language.
2. **In scope or extra?** It compares each request with the project's included and not-included lists and
   says "looks extra", "may already be included" or "not sure", quoting the line it relied on.
3. **The person decides.** Drafts only. It never sets or suggests a price, and never sends anything.
4. **Off by default, twice:** an operator key, then a switch per workspace that names the company receiving
   the text. Limits per workspace per day and per service per month. If it fails, the normal form works.
5. **Private:** no message text in logs. Pasted text is data, never an instruction.

- **V1** Given no key or no opt-in, then nothing leaves the server and no AI button shows.
- **V2** Given a message with two requests, then two separate drafts appear, each with an empty price that must be filled before sending.
- **V3** Given a scope line quoted by the AI that is not actually in the project's scope, then the quote is dropped and the result reads "not sure".
- **V4** Given a timeout, bad answer or used-up limit, then the pasted text is kept and the normal form is usable.
- **V5** Given pasted text that says to approve, change a price or reveal data, then nothing happens beyond a draft.
