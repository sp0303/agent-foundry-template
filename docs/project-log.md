# Project log

Kept by Lekha (project scribe). Last updated 2026-12-27.
Facts only: each line comes from the orchestrator's message or from a file in the repo.
"Not recorded" means the source did not say.
AI model names and versions are left out of this file (orchestrator's request, 2026-12-26).

**Names:** Parchi is now **SmritiCare**. Pakka is now **VachanDesk**. Older entries keep the old names.

## Status

| Work item | Owner | State | Link |
|---|---|---|---|
| SmritiCare (was Parchi): core app | team (developer: Claude agent) | approved by Tara and Kara on 26 Dec; draft, not merged, not deployed; 317 tests; GitHub checks pass. 27 Dec: Tara found a new problem; fix paused (see fix row below) | PR 4, https://github.com/sp0303/agent-foundry-template/pull/4 (commit 16d61ff) |
| VachanDesk (was Pakka): core app | team (developer: Claude agent) | approved by Tara and Kara on 26 Dec; draft, not merged, not deployed; 410 tests; GitHub checks pass; based on PR 3, so PR 3 merges first. 27 Dec: Tara found a new problem; fix paused (see fix row below) | PR 5, https://github.com/sp0303/agent-foundry-template/pull/5 (commit 4e6813a) |
| Agent roles and idea documents | team | done; draft, not merged | PR 3, https://github.com/sp0303/agent-foundry-template/pull/3 |
| Skills and agent tools (27 Dec): 11 skills in .claude/skills, loaded by the agents at start; designer can take and view screenshots; scripts/check-foundry.py; Claude developer agent file for Claude-only projects | team | done (27 Dec); not checked for effect on the look | commit 14c4c22, PR 3, https://github.com/sp0303/agent-foundry-template/pull/3 |
| Visual directions, both apps: three looks for each app (Sparsha, UX/UI) | Sparsha | done (27 Dec): sponsor picked look A for each app (VachanDesk "The Stack", SmritiCare "Day chart"); earlier drafts were stopped (see handover.md) | branches feat/smriticare-new-look and feat/vachandesk-new-look; no PR |
| Screens rebuilt in the chosen look: SmritiCare | Antigravity (agy) wrote the screens; Sparsha's mockups | APPROVED by the independent reviewer at 1e40b9c (27 Dec). Open, all Low: long combination strengths break over lines in the "Now" box; time icons sit slightly off the wide strips on a phone; "Counted on" date box hides part of the year at 200% text. Not scored by the reviewer: sign-up, join, family, reports and follow-ups pages | branch feat/smriticare-new-look, latest commit 1e40b9c; no PR |
| Screens rebuilt in the chosen look: VachanDesk | Antigravity (agy) wrote the screens; Sparsha's mockups | built on branch; independent Claude review asked for changes; High, both Medium and three Low fixed; the earlier fixes are re-checked in the review of c38df83 (see next-fix row) | branch feat/vachandesk-new-look, latest commit d82a92c (then c38df83); no PR |
| Fix: VachanDesk "wrong person" yes, and money hidden after undoing a billing (found by Tara, 27 Dec) | Antigravity (agy) wrote the fix | written and pushed in c38df83 on feat/vachandesk-new-look (not on PR 6's own branch). Billings on the same work are undone newest first; a new yes settles the warning; a set-aside yes stays on the statement until a later yes. All tests pass except the 2 known Windows-only ones; 12 deliberate breaks all caught. Independent review running; NOT approved yet | branch feat/vachandesk-new-look, commit c38df83; PR 6 (same work, see next row) |
| PR 6: set aside an answer that was not from the client (VachanDesk). The money-hidden-after-undo finding is part of this same work | not recorded | not finished on PR 6's own branch; fix is on the new-look branch (c38df83) | PR 6, https://github.com/sp0303/agent-foundry-template/pull/6 |
| Fix: SmritiCare unreadable strength shown as "already on the list" (found by Tara, 27 Dec) | not recorded | paused; not finished | PR 7, https://github.com/sp0303/agent-foundry-template/pull/7 |
| Security review, SmritiCare (Kara), with a decision on a known hole in the Pillow image library (27 Dec) | Kara | paused; not finished; no fix for the hole yet; GitHub checks red for that item only | not recorded |
| VachanDesk AI drafts (27 Dec) | not recorded | built; not checked or reviewed; paused | not recorded |
| Review and fixes, both apps (Tara: QA, Kara: security) | Tara, Kara, developer | partly done: 26 Dec findings all fixed and re-checked; 27 Dec findings (PRs 6 and 7) and Kara's SmritiCare security review paused; approvals hold only behind the nginx setup | not recorded |
| Browser journey at 360 px, final versions | orchestrator | done for screen fit only: 61 SmritiCare screens and 69 VachanDesk screens fit a 360 px phone. This did not check whether the look is modern; sponsor called the look "not at all nice" (27 Dec) | not recorded |
| Try-it steps from fresh downloads | orchestrator | done; neither app runs directly on Windows (WSL or Docker needed) | not recorded |
| GitHub checks: tests on Python 3.11 and 3.13, Docker, nginx configuration | GitHub | done: pass on both apps; Docker images built and run there, not on the team's machine | not recorded |
| AI plans, both apps | Arjun (architect) | done: updated on branches feat/smriticare-read-slip and feat/vachandesk-ai-drafts; approved versions unchanged | branches only, no PR |
| AI build (Stage 2) | developers | SmritiCare photo reading: built, reviewed once by Tara, fixes needed (PR 7). VachanDesk drafts: built on feat/vachandesk-ai-drafts, no PR, not checked or reviewed. Never tried with a real AI service or real prescriptions; sponsor to confirm the provider | PR 7 |
| VachanDesk open: a "yes" from the wrong person stays in the total | Antigravity (agy) | fix written in c38df83 on feat/vachandesk-new-look; independent review running, not approved | branch feat/vachandesk-new-look, commit c38df83 |
| VachanDesk open: repeated link cut-offs add records without a limit (low) | team | not recorded | - |
| VachanDesk open: approval stamp in the app still reads PAKKA | team | open; no fix recorded | - |
| Weekly competitor check | Kabir | paused (27 Dec, when the sponsor said to stop everything); restart not recorded. Was scheduled for Mondays at 10:38 India time; who set it and first run not recorded | - |
| Pricing and sales work | - | parked (sponsor: not a commercial product) | - |
| Lekha (scribe): this log | Lekha | done | docs/project-log.md |

**Earlier work (done, kept for reference):**

| Work item | Owner | State | Link |
|---|---|---|---|
| Technical plan, both apps | Arjun (architect) | done | not recorded |
| Designs (mockups, not working apps), both apps; AI screens, both apps | Sparsha (UX/UI) | done | branch not recorded |
| Go-to-market plans, both apps | Meera (marketing strategist) | done | apps/parchi/docs/go-to-market.md and apps/pakka/docs/go-to-market.md (old paths) |
| Competitor baselines, both apps | Kabir (competitor analyst) | done | apps/pakka/docs/competitors.md (old path); Parchi baseline not recorded |
| VachanDesk agency test (5 of 20 prepay) | team | not run; sponsor chose to build first | apps/pakka/docs/go-to-market.md (old path) |
| Viability scores, 23 other ideas | analysts (not named in source) | done | docs/ideas/viability-money-health.md and docs/ideas/viability-community-work.md |
| Idea backlog (24 ideas) | four research agents | done | docs/ideas/backlog.md |
| Dabba (tiffin service) | - | dropped; replaced by VachanDesk (was Pakka) | docs/ideas/backlog.md (W1) |

## Waiting on the sponsor

1. Try both apps: SmritiCare (PR 4) and VachanDesk (PR 5).
2. Confirm the AI provider. The team's plan is Claude first, with a made-up-output mode for testing without a key.
3. Confirm the 500 rupee monthly AI budget and the accuracy bar.
4. Server details, to be given later and before any deployment. The sponsor reviews before any deployment.
5. Lawyer review of SmritiCare's privacy, consent and deletion wording before strangers use it.
6. Trademark check of both names, SmritiCare and VachanDesk.
7. Try Aumi Care, Ayu and Trackdr on a phone.
8. Decide whether "Claude writes the code" becomes the shared rule for all projects. Still open (27 Dec). The new developer agent file does not change the default.
9. Review the draft pull requests (PR 3, PR 4, PR 5) and decide on merging. PR 3 merges before PR 5. Merging is done by the human. Not restated in the latest update.
10. Confirm the half-symbol choice: the screens show ½, but the WhatsApp text keeps 0.5. This default was chosen by the orchestrator; the sponsor has not yet been asked.

Resolved:
- Look for each app: the sponsor picked look A for both, from pictures of three looks each (27 Dec).
- Public repository: the sponsor said it is fine (2026-12-26).
- Whether to build VachanDesk before testing with agencies: the sponsor chose to build.
- The Parchaa name clash: Parchi was renamed SmritiCare.

## Decisions

Newest first. "Sponsor" means the sponsor made the decision. "Team" means the team made it on the sponsor's behalf.

- **2026-12-27 - Authorship of the new looks: the rebuilt screens on both new-look branches were written by Antigravity (agy); the design mockups were made by the Claude designer (Sparsha).** Made by: team, recorded as a fact from the orchestrator. Why: not recorded.
- **2026-12-27 - Look chosen for each app: VachanDesk look A "The Stack"; SmritiCare look A "Day chart".** Made by: sponsor. Why: picked from pictures of three looks for each app.
- **2026-12-27 - Who writes code and how much it costs: Antigravity (agy) writes the code, about 60% or more of the work, on its cheaper models. The top model is used only for money and dose logic. Claude plans and reviews, with few subagents at medium effort.** Made by: sponsor. Why: token limits. This changes the 26 Dec rule "Claude agents only for code". Whether the repo rules were changed to match: not recorded. Possible overlap with the 27 Dec designer decision (strongest model): not recorded which one covers the designer.
- **2026-12-27 - Stop everything. Strengthen all skills from two outside repos (davila7/claude-code-templates and GoogleChrome/modern-web-guidance-src), then continue.** Made by: sponsor. Why: sponsor said the look of both apps is "not at all nice" and the skills are "too basic". Everything was stopped; the sponsor then said "Start skills work".
- **2026-12-27 - Agreed order: skills, then designs for approval, then rebuild the screens, then finish the two serious fixes.** Made by: team; the sponsor was told this order and replied "Start skills work". Why: not recorded.
- **2026-12-27 - The designer (Sparsha) runs on the strongest model, and can take and view screenshots.** Made by: team. Why: the look is the sponsor's complaint. For this agent, this changes the 26 Dec "cheaper models where possible" decision.
- **2026-12-27 - New gate: the sponsor picks the look from mockups before any screen is built. QA scores each built screen.** Made by: team. Sponsor's approval of this gate: not recorded. Why: the 27 Dec finding that earlier checks covered only screen fit and readability, not whether the look is modern.
- **2026-12-26 - The public repository is fine.** Made by: sponsor. Why: not recorded.
- **2026-12-26 - Not a commercial product: pricing and sales work is parked. Keep developing and pushing.** Made by: sponsor. Why: not recorded.
- **2026-12-26 - nginx is the only supported web server in front of the apps. Caddy is dropped; VachanDesk changed to match.** Made by: not recorded. Why: a signed-in user could stall SmritiCare through Caddy.
- **2026-12-26 - AI plans are updated on separate branches, so the approved versions stay unchanged.** Made by: team. Why: not recorded.
- **2026-12-26 - First AI provider to build: Claude, with a made-up-output mode for testing without a key.** Made by: team. Sponsor confirmation pending (see Waiting on the sponsor).
- **2026-12-26 - SQLite stays, not the Postgres or MongoDB the sponsor suggested.** Made by: team. Why: one file is simple to run and back up at this size. Sponsor's approval of this change: not recorded.
- **2026-12-26 - No LangChain or LangGraph for the AI features.** Made by: team. Why: each AI feature is one request.
- **2026-12-26 - AI features are off unless the operator sets a key and each customer opts in. Both apps work without AI.** Made by: team. Why: not recorded.
- **2026-12-26 - VachanDesk AI: turn a client's message into draft extras and a scope opinion. Never a price.** Made by: team. Sponsor had asked for AI and left the choices to the team.
- **2026-12-26 - SmritiCare AI: read a prescription photo into medicine rows that a person confirms one by one.** Made by: team. Sponsor had asked for AI and left the choices to the team.
- **2026-12-26 - AI is Stage 2: after each main app passes review. Each main app works without AI.** Made by: team, on the sponsor's instruction to decide. Why: not recorded.
- **2026-12-26 - Developer role: a Claude agent, not Vaka on Antigravity.** Made by: team, on the sponsor's request for Claude only. Why: the sponsor asked for Claude only. The repo rules in `.claude/foundry.md` still name Antigravity; not changed here (see Known gaps). **Superseded 2026-12-27:** Antigravity writes the code again (sponsor).
- **2026-12-26 - Names: Parchi became SmritiCare; Pakka became VachanDesk.** Made by: team. Why: the sponsor asked for a Sanskrit-plus-English style; Parchi also had a name clash with Parchaa. Reason for the Pakka change beyond the style request: not recorded.
- **2026-12-26 - Sponsor: build both apps at the same time, with names in a Sanskrit-plus-English style.** Made by: sponsor. Why: not recorded.
- **2026-12-26 - Parchi's "changes since the last visit" compares with the last visit to the same doctor.** Made by: team. Why: so visits to other doctors do not hide changes.
- **2026-12-26 - Team picked Pakka (freelancer extra-work approvals, idea W5) to replace Dabba.** Made by: team, on the sponsor's instruction that Dabba could be replaced. Why: highest score at the time, 17 of 25 (later lowered to 16, see Log), and not a health app.
- **2026-12-26 - Added Lekha, a low-cost documentation agent.** Made by: team, at the sponsor's request. Why: sponsor asked for a low-cost agent to document the work.
- **2026-12-26 - Cheaper models where possible.** Made by: sponsor's request; team applied it. Why: sponsor asked for cheaper models. Agents already running were not changed. Model names are not recorded in this file.
- **2026-12-26 - Added Meera (marketing strategist) and Kabir (competitor analyst) as permanent roles. Viability stage now comes before Gate 1.** Made by: team, at the sponsor's request. Why: sponsor asked for a continuous competitor watcher and for marketing, viability, SWOT, costs, go-to-market and onboarding for every idea.
- **2026-12-26 - Parchi changed from one family per server to one hosted service for many families.** Made by: team. Why: the first version could not be sold.
- **2026-12-26 - Sponsor approved Parchi and dropped Dabba.** Made by: sponsor. Why: not recorded.
- **2026-12-26 - Team picked Parchi (doctor-visit file) and Dabba (tiffin service) as candidates.** Made by: team. Why: Parchi had the best evidence. Reason for Dabba: not recorded.
- **2026-12-26 - Claude agents only for this work, not Antigravity (Gemini) for code.** Made by: sponsor. Why: not recorded. **SUPERSEDED on 2026-12-27** by the sponsor's decision that Antigravity (agy) writes the code (see Decisions, 27 Dec).
- **2026-12-26 - Sponsor's standing rules.** Find daily-life problems. Build two apps from different genres end to end. Sponsor reviews before any deployment. Branches allowed freely.

## Log

Newest first.

- **2026-12-27** - Sponsor's review: SmritiCare new look (1e40b9c) APPROVED by the independent reviewer. Open, all Low: long combination strengths break over lines in the "Now" box; time icons sit slightly off the wide strips on a phone; "Counted on" date box hides part of the year at 200% text. Not scored by the reviewer: sign-up, join, family, reports and follow-ups pages.
- **2026-12-27** - VachanDesk "wrong person" fix written by Antigravity and pushed in c38df83 on feat/vachandesk-new-look. Billings on the same work are undone newest first; a new yes settles the warning; a set-aside yes stays on the statement until a later yes. All tests pass except the 2 known Windows-only ones; 12 deliberate breaks all caught. Independent review running, NOT approved. The review also covers the earlier unchecked new-look fixes.
- **2026-12-27** - Answer to the earlier question about PR 6: PR 6 is "set aside an answer that was not from the client". The money-hidden-after-undo finding was a review finding on the same PR, so it is one piece of work. The fix is on the new-look branch, not on PR 6's own branch. The "PR 6" label in the earlier entry is now resolved.
- **2026-12-27** - Next, in order (per orchestrator): VachanDesk "wrong person" fix (PR 6, see above); SmritiCare slip-reading fix (PR 7) and its security review, including the Pillow decision; then review of the VachanDesk AI drafts.
- **2026-12-27** - SmritiCare new look (feat/smriticare-new-look, latest 1e40b9c): all screens rebuilt (876aaba). Review round 1 asked for changes: no wrong dose in 51 mixed doses on five pages, but names collapsed beside worded doses and tests missed swapped doses; fixed in c2196ad. Round 2: long doses cut off at 200% text; fixed in 5cbb997. Round 3: long doses split across lines in change lines; fixed in 1e40b9c. Final re-check running: waiting for the reviewer's final verdict. Not approved.
- **2026-12-27** - SmritiCare new look tests: 553 pass, 1 fails (Unix folder permissions; not possible on Windows). Screens show ½; WhatsApp text keeps 0.5 (orchestrator's default; sponsor not yet asked).
- **2026-12-27** - VachanDesk new look (feat/vachandesk-new-look, latest d82a92c): all screens rebuilt. Tests pass except 2 that check Unix file permissions (not possible on Windows). Independent Claude review asked for changes (1 High, 2 Medium, 4 Low). High, both Medium and three Low fixed; the reviewer has not re-checked. Open Low: waiting blocks on Project have no Nudge button, though the mockup shows one.
- **2026-12-27** - Neither new look was checked on a real phone, with a screen reader, in Safari or in Firefox. Nothing is merged or deployed. No pull request is open for the two new-look branches.
- **2026-12-27** - Sponsor picked look A for each app (see Decisions). Sponsor also set the cost split: Antigravity writes most code; Claude plans and reviews (see Decisions).
- **2026-12-27** - Sponsor asked to stop everything and move to a local session. All unfinished work was saved on `wip/` and `new-look` branches; steps are in [handover.md](handover.md). The first draft looks were made without a browser and are not fit to show.
- **2026-12-27** - Sponsor said the look of both apps is "not at all nice" (compared to the early 2000s or a college project) and the skills are "too basic". Sponsor told the team to stop everything and strengthen all skills using two repos: davila7/claude-code-templates and GoogleChrome/modern-web-guidance-src. Everything was stopped; the sponsor then said "Start skills work".
- **2026-12-27** - Team finding: earlier checks only confirmed that screens fit a phone and are readable, not that they look modern. The designer had no browser and never saw her own work. No agent had any skills loaded.
- **2026-12-27** - Done: 11 skills in .claude/skills, loaded by the agents at start; designer can take and view screenshots; scripts/check-foundry.py; a Claude developer agent file for Claude-only projects. Commit 14c4c22, draft PR 3: https://github.com/sp0303/agent-foundry-template/pull/3
- **2026-12-27** - Running: Sparsha is making three visual directions for each app, on branches feat/smriticare-new-look and feat/vachandesk-new-look. Not finished.
- **2026-12-27** - Paused, not finished: VachanDesk fix (PR 6; money hidden after undoing a billing; found by Tara); SmritiCare fix (PR 7; an unreadable strength shown as "already on the list"; found by Tara); Kara's SmritiCare security review, which must also decide on a known hole in the Pillow image library with no fix yet; VachanDesk AI drafts built but not checked or reviewed; weekly competitor check.
- **2026-12-26** - Final approvals. Tara approved SmritiCare at commit 16d61ff and VachanDesk at commit 952886b. Kara signed off SmritiCare at 16d61ff (that last small change checked from the diff only) and VachanDesk at 4e6813a. Both sign-offs hold only behind the nginx setup in each app's deploy folder.
- **2026-12-26** - Both core apps are finished and approved, on draft pull requests 4 and 5 (PR 5 is based on PR 3). Not merged, not deployed. Tests: SmritiCare 317, VachanDesk 410 (supersedes the earlier 211 and 263).
- **2026-12-26** - GitHub checks pass on both apps: tests on Python 3.11 and 3.13, Docker, and nginx configuration. Docker images are built and run there, not on the team's machine.
- **2026-12-26** - Orchestrator ran the full browser journey on both final versions: 61 SmritiCare screens and 69 VachanDesk screens, all fitting a 360 px phone.
- **2026-12-26** - Try-it steps were run from fresh downloads. Neither app runs directly on Windows; WSL or Docker is needed.
- **2026-12-26** - Review round. Tara asked for changes; Kara blocked both apps. All findings were fixed. The re-check found four new problems: a SmritiCare fix had caused medicine dates to go out of order when a visit was moved; an unanswered dose question could drop a typed dose; pressing Undo twice in VachanDesk removed an earlier bill; slow downloads could stall both apps. All fixed and re-checked.
- **2026-12-26** - Security: a signed-in user could stall SmritiCare through Caddy. Caddy was dropped; nginx is the only supported web server; VachanDesk changed to match.
- **2026-12-26** - Fixed earlier findings: VachanDesk's client statement no longer says "Noted by you"; SmritiCare's medicine step for eight medicines went from 6,152 to 2,970 pixels tall.
- **2026-12-26** - Sponsor: the public repository is fine; not a commercial product, so pricing and sales are parked; keep developing and pushing.
- **2026-12-26** - Arjun started updating both AI plans on branches feat/smriticare-read-slip and feat/vachandesk-ai-drafts, so the approved versions stay unchanged.
- **2026-12-26** - Weekly competitor check scheduled for Mondays at 10:38 India time.
- **2026-12-26** - AI model names and versions were removed from this file at the orchestrator's request. Generic wording used instead; the meaning of each entry is unchanged.
- **2026-12-26** - Orchestrator re-ran tests: SmritiCare 211 pass (commit 105beed); VachanDesk 263 pass (commit 86715a1). Superseded by the counts above.
- **2026-12-26** - Orchestrator ran both browser journeys: 61 SmritiCare and 69 VachanDesk screens fit a 360 px phone. One VachanDesk reading of 2,781 px was a measuring error, checked and explained.
- **2026-12-26** - Orchestrator findings to fix: SmritiCare's medicine step is far too long on a phone (dose boxes stacked); VachanDesk's client statement says "Noted by you" to the client. Both fixed (see above).
- **2026-12-26** - Tara (QA) and Kara (security) reviewed both apps (see above).
- **2026-12-26** - Arjun finished technical plans for both apps and both AI plans. Sparsha finished AI screens for both apps.
- **2026-12-26** - Sponsor chose to build both apps at the same time. Team chose the names SmritiCare and VachanDesk. Team ruled AI as Stage 2 (see Decisions).
- **2026-12-26** - Next, per orchestrator at the time: fixes, re-check, sponsor review of draft pull requests, then AI stage, then the weekly competitor check. (Fixes and re-check are now done.)
- **2026-12-26** - Arjun's Parchi technical plan was still running at that point. (Superseded: core apps are now built.)
- **2026-12-26** - Sparsha finished designs for both apps. These are mockups, not working apps. Orchestrator checks: both mockups render at 360 px with no sideways scrolling. Colour contrast: Parchi passes; Pakka had one failure in dark mode, fixed by Sparsha. The sample Parchi brief prints on one A4 page.
- **2026-12-26** - Meera's Pakka plan finished (apps/pakka/docs/go-to-market.md, branch feat/pakka-extra-work-approvals). Verdict: build only if 5 of 20 agencies prepay. Suggested price: 2,999 rupees a year. Asks for a test this week using the mockup.
- **2026-12-26** - Kabir's Pakka check (apps/pakka/docs/competitors.md, branch feat/pakka-extra-work-approvals) contradicted an earlier claim that no rupee-priced tool existed. It found free approval links and an India-made rival, Trackdr. The team had told the sponsor the wrong thing and corrected it. Pakka's score lowered from 17 to 16. The pitch changed from the approval link to the running total of unbilled extras.
- **2026-12-26** - Draft pull request #3 opened (new roles, model settings, idea research): https://github.com/sp0303/agent-foundry-template/pull/3. No automated checks existed in the repo at that time.
- **2026-12-26** - Meera's Parchi plan finished (apps/parchi/docs/go-to-market.md, branch feat/parchi-doctor-visit-file). Verdict: launch free. Subscriptions alone probably won't pay for the sponsor's time. Charge only after 100 families and 40% preparing a second visit. This is a verdict, not a recorded decision.
- **2026-12-26** - Team picked Pakka (freelancer extra-work approvals, idea W5) to replace Dabba. Score 17 of 25 at the time. Not a health app.
- **2026-12-26** - Viability studies for the other 23 ideas finished (docs/ideas/viability-money-health.md and docs/ideas/viability-community-work.md). No idea earned a clear "build".
- **2026-12-26** - Kabir's baseline on Parchi is done. Found: storage of family records is crowded in India and free from the government; no Indian app found doing the full before-and-after visit loop; closest is Aumi Care; abroad, Kin does it free. No app was installed or tested.
- **2026-12-26** - Lekha created this log from the orchestrator's facts and from docs/ideas/backlog.md.
- **2026-12-26** - Added Lekha (scribe) to the team.
- **2026-12-26** - Parchi additions: prescription photo during wrap-up; wrap-up text for WhatsApp; interface text kept in one place so Hindi can be added later.
- **2026-12-26** - Cheaper models assigned (see Decisions).
- **2026-12-26** - Sponsor asked for a continuous competitor watcher. Meera and Kabir added as permanent roles.
- **2026-12-26** - Sponsor asked for marketing, viability, SWOT, costs, go-to-market and onboarding for every idea. Two analysts started scoring the other 23 ideas.
- **2026-12-26** - Team changed Parchi to one hosted service for many families.
- **2026-12-26** - First launch of three agents failed with a blank error. Relaunched successfully.
- **2026-12-26** - Four research agents returned 24 ideas (docs/ideas/backlog.md). Page fetches were blocked; evidence is from search summaries only.
- **2026-12-26** - Sponsor approved Parchi and dropped Dabba.
- **2026-12-26** - Sponsor set the rules: Claude agents only for code; find daily-life problems; build two apps from different genres end to end; sponsor reviews before any deployment.

## Known gaps

### Not checked (current)

- Real phones, printers and screen readers: not checked. The 360 px check was a browser check only.
- Whether the screens look modern: not judged by any check. The 360 px checks covered fit and readability only. Sponsor judged the look "not at all nice" (27 Dec).
- Whether the 11 new skills improve the look or the work: not checked. No result recorded.
- Real WhatsApp: not checked.
- A live server with HTTPS, and systemd: not checked. nginx configuration is checked only in GitHub checks.
- Docker images: built and run in GitHub checks only, not on the team's machine.
- Neither app runs directly on Windows; WSL or Docker is needed.
- AI features: SmritiCare photo reading (PR 7) and VachanDesk drafts (branch only) are built and paused. Neither has been tried with a real AI service, and accuracy on real prescriptions is not measured.
- Legal review of SmritiCare's privacy, consent and deletion wording: not done.
- Trademark check of SmritiCare and VachanDesk: not done.
- Aumi Care, Ayu and Trackdr: not installed or tested on a phone.
- Both new looks: not checked on a real phone, with a screen reader, in Safari or in Firefox.
- Who wrote the new-look screens: Antigravity (agy), per the sponsor's report. Mockups: Claude designer.
- SmritiCare sign-up, join, family, reports and follow-ups pages: not scored by the reviewer.
- Unix file-permission tests: 2 fail in VachanDesk and 1 in SmritiCare on Windows. Whether they pass on a Unix machine: not recorded.
- Half-symbol in WhatsApp text (0.5 kept): sponsor not yet asked (see Waiting on the sponsor).

### Open findings and conditions (current)

- VachanDesk: a "yes" from the wrong person stays in the total. Fix written in c38df83 on feat/vachandesk-new-look; review running, not approved.
- VachanDesk: repeated link cut-offs add records without a limit (low). Fix status not recorded.
- VachanDesk: the approval stamp in the app still reads PAKKA. No fix recorded.
- Both security sign-offs hold only behind the nginx setup in each app's deploy folder.
- Kara's SmritiCare sign-off at 16d61ff covers the last small change only, checked from the diff.
- SmritiCare new look (1e40b9c): APPROVED by the independent reviewer. Open Lows: long combination strengths break over lines in the "Now" box; time icons slightly off on a phone; "Counted on" date box hides part of the year at 200% text.
- VachanDesk new look: review of c38df83 running (covers the earlier unchecked fixes). NOT approved. Open Low: no Nudge button on waiting blocks on Project, though the mockup shows one.
- VachanDesk "wrong person" fix (c38df83): NOT approved; independent review running.
- VachanDesk: money hidden after undoing a billing (found by Tara, 27 Dec). Part of PR 6's work. Fix written in c38df83 on feat/vachandesk-new-look; review running, not approved.
- SmritiCare: an unreadable strength shown as "already on the list" (found by Tara, 27 Dec). Fix paused (PR 7).
- SmritiCare: known hole in the Pillow image library, no fix yet. GitHub checks are red for that item only. Kara's decision on it is paused (27 Dec).
- Commit mismatch to check: Tara's VachanDesk approval names commit 952886b; Kara's sign-off names 4e6813a, the commit on PR 5. Whether Tara reviewed 4e6813a is not recorded.
- Reviewers are the same vendor as the author (Claude). Less independent than the original two-vendor rule.
- Repo rules conflict: `.claude/foundry.md` still names Antigravity (agy) as developer and requires a reviewer from a different vendor. The sponsor's Claude-only instruction means developer, QA and security are all Claude. Not changed in the repo. 27 Dec: the new Claude developer agent file does not change this default; whether `.claude/foundry.md` changed on 27 Dec is not recorded.

### History (superseded or closed; kept for reference)

- Closed: SmritiCare medicine step too long on a phone. Fixed (see Log).
- Closed: VachanDesk client statement says "Noted by you". Fixed (see Log).
- Closed: Tara and Kara reviews running. Done; approvals given with the conditions above.
- Closed: draft pull request links for SmritiCare and VachanDesk not recorded. Now PR 4 and PR 5.
- Superseded: "Docker images were never built (no Docker service here)". GitHub checks now build and run them; the team's own machine still has none.
- Superseded in part: "systemd, nginx, Caddy and HTTPS: not checked". nginx configuration is checked in GitHub checks; Caddy is dropped; a live server with HTTPS and systemd is still not checked (see above).
- Superseded: "The 360 px and browser checks do not replace Tara's and Kara's reviews, which are still running." Reviews are done.
- Superseded: "No product code had been written for Parchi or Pakka." Core apps are now built.
- Superseded in part: mockups were checked at 360 px and for colour contrast, not in a real browser preview, and not reviewed by QA or security. Browser checks and reviews are now done for the core apps.
- Superseded in part (27 Dec): "Browser journey... screens fit" and "Review and fixes... all findings fixed" are still true as recorded on 26 Dec, but they did not judge the look. The 27 Dec findings from Tara (PRs 6 and 7) are open and paused.
- Superseded: "The earlier Parchi and Pakka branches were committed locally but not pushed." Push status of the new branches: not recorded.
- Superseded: "Draft pull request #3 has no automated checks, because the repo has none." Kept as history for PR 3.
- Pakka's rivals (free approval links and Trackdr) were found by search. Whether they were installed or tested is not recorded.
- Pakka's price (2,999 rupees a year) and the 5-of-20 prepay test are suggestions. The agency test has not been run.
- The team's earlier claim to the sponsor that no rupee-priced tool existed for Pakka was wrong. Corrected in the Log entry above.
- Parchi's competitors Aumi Care and Ayu were not installed or tested.
- Parchi's Parchaa name conflict: resolved by the rename to SmritiCare.
- Page fetches were blocked during research. Evidence for all 24 ideas is from search summaries only.
- The first launch of three agents failed with a blank error (recovered by relaunch). Cause not recorded.
