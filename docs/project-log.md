# Project log

Kept by Lekha (project scribe). Last updated 2026-12-26.
Facts only: each line comes from the orchestrator's message or from a file in the repo.
"Not recorded" means the source did not say.

**Name changes (2026-12-26):** Parchi is now **SmritiCare**. Pakka is now **VachanDesk**.
Older entries below keep the old names as history. The VachanDesk approval stamp in the app still reads PAKKA (see Known gaps).

## Status

| Work item | Owner | State | Link |
|---|---|---|---|
| SmritiCare (was Parchi): core app built | team (developer: Claude Sonnet) | done: built; 211 tests pass (re-run by orchestrator) | branch feat/smriticare-doctor-visit-file, folder apps/smriticare, commit 105beed |
| VachanDesk (was Pakka): core app built | team (developer: Claude Sonnet) | done: built; 263 tests pass (re-run by orchestrator) | branch feat/vachandesk-extra-work-approvals, folder apps/vachandesk, commit 86715a1 |
| Browser check at 360 px phone width, both apps | orchestrator | done: 61 SmritiCare screens and 69 VachanDesk screens fit; one VachanDesk 2,781 px reading was a measuring error, checked and explained | not recorded |
| Fixes: SmritiCare medicine step too long on a phone (dose boxes stacked); VachanDesk client statement says "Noted by you" | team | planned | - |
| Review of both apps: Tara (QA) and Kara (security) | Tara, Kara | running | - |
| Re-check after fixes | team | planned | - |
| Draft pull requests for both apps | team | planned (sponsor review next) | not recorded |
| AI plan, both apps | Arjun (architect) | done | not recorded |
| AI screens, both apps | Sparsha (UX/UI) | done | not recorded |
| AI build (Stage 2, after each main app passes review) | team | planned, waiting on sponsor | - (no AI code exists yet) |
| Parchi (SmritiCare): technical plan | Arjun (architect) | done (plan covers both apps; earlier status was running) | not recorded |
| Parchi (SmritiCare): design (mockup, not a working app) | Sparsha (UX/UI, Sonnet) | done | branch not recorded |
| Parchi (SmritiCare): go-to-market plan | Meera (marketing strategist, Sonnet) | done | apps/parchi/docs/go-to-market.md on branch feat/parchi-doctor-visit-file (old path) |
| Parchi (SmritiCare): competitor baseline | Kabir (competitor analyst, Sonnet) | done | not recorded |
| Pakka (VachanDesk): competitor check | Kabir (competitor analyst, Sonnet) | done | apps/pakka/docs/competitors.md on branch feat/pakka-extra-work-approvals (old path) |
| Pakka (VachanDesk): design (mockup, not a working app) | Sparsha (UX/UI, Sonnet) | done | branch not recorded |
| Pakka (VachanDesk): go-to-market plan | Meera (marketing strategist, Sonnet) | done | apps/pakka/docs/go-to-market.md on branch feat/pakka-extra-work-approvals (old path) |
| Pakka (VachanDesk): agency test (5 of 20 prepay) | team | not recorded (sponsor chose to build first) | apps/pakka/docs/go-to-market.md (old path) |
| Draft pull request #3: new roles, model settings, idea research | not recorded | done (pushed; draft) | https://github.com/sp0303/agent-foundry-template/pull/3 |
| Viability scores, 23 other ideas: money and health | analyst (not named in source) | done | docs/ideas/viability-money-health.md |
| Viability scores, 23 other ideas: community and work | analyst (not named in source) | done | docs/ideas/viability-community-work.md |
| Idea backlog (24 ideas) | four research agents | done | docs/ideas/backlog.md |
| Weekly competitor check | Kabir | planned | - |
| Lekha (scribe, Haiku): this log | Lekha | done | docs/project-log.md |
| Dabba (tiffin service) | - | dropped; replaced by Pakka (now VachanDesk) | docs/ideas/backlog.md (W1) |

Model notes: agents already running keep their original model. Opus: Arjun, Tara, Kara.
Sonnet: Kabir, Meera, Sparsha, Vihaan, Ira and the developer (Claude Sonnet). Lekha: Haiku.

## Waiting on the sponsor

1. Which AI provider to use first. Claude is suggested.
2. Confirm the 500 rupee monthly AI budget and the accuracy bar.
3. Try Aumi Care, Ayu and Trackdr on a phone.
4. Lawyer review of SmritiCare's privacy, consent and deletion wording before strangers use it.
5. Trademark check of both names, SmritiCare and VachanDesk.
6. Decide whether "Claude writes the code" becomes the shared rule for all projects.
7. Review the draft pull requests once they exist (next step after fixes and re-check).
8. Server details, to be given later and before any deployment. The sponsor reviews before any deployment.

Resolved:
- Whether to build VachanDesk before testing with agencies. The sponsor chose to build.
- The Parchaa name clash. Parchi was renamed SmritiCare.

## Decisions

Newest first. "Sponsor" means the sponsor made the decision. "Team" means the team made it on the sponsor's behalf.

- **2026-12-26 - Database: SQLite stays, not the Postgres or MongoDB the sponsor suggested.** Made by: team. Why: one file is simple to run and back up at this size. Sponsor's approval of this change: not recorded.
- **2026-12-26 - No LangChain or LangGraph for the AI features.** Made by: team. Why: each AI feature is one request.
- **2026-12-26 - AI features are off unless the operator sets a key and each customer opts in. Both apps work without AI.** Made by: team. Why: not recorded.
- **2026-12-26 - VachanDesk AI: turn a client's message into draft extras and a scope opinion. Never a price.** Made by: team. Sponsor had asked for AI and left the choices to the team.
- **2026-12-26 - SmritiCare AI: read a prescription photo into medicine rows that a person confirms one by one.** Made by: team. Sponsor had asked for AI and left the choices to the team.
- **2026-12-26 - AI is Stage 2: after each main app passes review. Each main app works without AI.** Made by: team, on the sponsor's instruction to decide. Why: not recorded.
- **2026-12-26 - Developer role: Claude Sonnet, not Vaka on Antigravity.** Made by: team, on the sponsor's request for Claude only. Why: the sponsor asked for Claude only. The repo rules in `.claude/foundry.md` still name Antigravity; not changed here (see Known gaps).
- **2026-12-26 - Names: Parchi became SmritiCare; Pakka became VachanDesk.** Made by: team. Why: the sponsor asked for a Sanskrit-plus-English style; Parchi also had a name clash with Parchaa. Reason for the Pakka change beyond the style request: not recorded.
- **2026-12-26 - Sponsor: build both apps at the same time, with names in a Sanskrit-plus-English style.** Made by: sponsor. Why: not recorded.
- **2026-12-26 - Parchi's "changes since the last visit" compares with the last visit to the same doctor.** Made by: team. Why: so visits to other doctors do not hide changes.
- **2026-12-26 - Team picked Pakka (freelancer extra-work approvals, idea W5) to replace Dabba.** Made by: team, on the sponsor's instruction that Dabba could be replaced. Why: highest score at the time, 17 of 25 (later lowered to 16, see Log), and not a health app.
- **2026-12-26 - Added Lekha, a low-cost documentation agent (Haiku).** Made by: team, at the sponsor's request. Why: sponsor asked for a low-cost agent to document the work.
- **2026-12-26 - Cheaper models where possible.** Made by: sponsor's request; team applied it. Opus: Arjun, Tara, Kara. Sonnet: Kabir, Meera, Sparsha, Vihaan, Ira, developer. Why: sponsor asked for cheaper models. Agents already running were not changed.
- **2026-12-26 - Added Meera (marketing strategist) and Kabir (competitor analyst) as permanent roles. Viability stage now comes before Gate 1.** Made by: team, at the sponsor's request. Why: sponsor asked for a continuous competitor watcher and for marketing, viability, SWOT, costs, go-to-market and onboarding for every idea.
- **2026-12-26 - Parchi changed from one family per server to one hosted service for many families.** Made by: team. Why: the first version could not be sold.
- **2026-12-26 - Sponsor approved Parchi and dropped Dabba.** Made by: sponsor. Why: not recorded.
- **2026-12-26 - Team picked Parchi (doctor-visit file) and Dabba (tiffin service) as candidates.** Made by: team. Why: Parchi had the best evidence. Reason for Dabba: not recorded.
- **2026-12-26 - Claude agents only for this work, not Antigravity (Gemini) for code.** Made by: sponsor. Why: not recorded.
- **2026-12-26 - Sponsor's standing rules.** Find daily-life problems. Build two apps from different genres end to end. Sponsor reviews before any deployment. Branches allowed freely.

## Log

Newest first.

- **2026-12-26** - Orchestrator re-ran tests: SmritiCare 211 pass (commit 105beed); VachanDesk 263 pass (commit 86715a1).
- **2026-12-26** - Orchestrator ran both browser journeys: 61 SmritiCare and 69 VachanDesk screens fit a 360 px phone. One VachanDesk reading of 2,781 px was a measuring error, checked and explained.
- **2026-12-26** - Orchestrator findings to fix: SmritiCare's medicine step is far too long on a phone (dose boxes stacked); VachanDesk's client statement says "Noted by you" to the client.
- **2026-12-26** - Tara (QA) and Kara (security) are reviewing both apps. Running.
- **2026-12-26** - Arjun finished technical plans for both apps and both AI plans. Sparsha finished AI screens for both apps.
- **2026-12-26** - Sponsor chose to build both apps at the same time. Team chose the names SmritiCare and VachanDesk. Team ruled AI as Stage 2 (see Decisions).
- **2026-12-26** - Next, per orchestrator: fixes, re-check, sponsor review of draft pull requests, then AI stage, then the weekly competitor check.
- **2026-12-26** - Arjun's Parchi technical plan is still running. No app code exists yet for Parchi or Pakka. (Superseded by the entry above: core apps now built.)
- **2026-12-26** - Sparsha finished designs for both apps. These are mockups, not working apps. Orchestrator checks: both mockups render at 360 px with no sideways scrolling. Colour contrast: Parchi passes; Pakka had one failure in dark mode, fixed by Sparsha. The sample Parchi brief prints on one A4 page.
- **2026-12-26** - Meera's Pakka plan finished (apps/pakka/docs/go-to-market.md, branch feat/pakka-extra-work-approvals). Verdict: build only if 5 of 20 agencies prepay. Suggested price: 2,999 rupees a year. Asks for a test this week using the mockup.
- **2026-12-26** - Kabir's Pakka check (apps/pakka/docs/competitors.md, branch feat/pakka-extra-work-approvals) contradicted an earlier claim that no rupee-priced tool existed. It found free approval links and an India-made rival, Trackdr. The team had told the sponsor the wrong thing and corrected it. Pakka's score lowered from 17 to 16. The pitch changed from the approval link to the running total of unbilled extras.
- **2026-12-26** - Draft pull request #3 opened (new roles, model settings, idea research): https://github.com/sp0303/agent-foundry-template/pull/3. No automated checks exist in the repo.
- **2026-12-26** - Meera's Parchi plan finished (apps/parchi/docs/go-to-market.md, branch feat/parchi-doctor-visit-file). Verdict: launch free. Subscriptions alone probably won't pay for the sponsor's time. Charge only after 100 families and 40% preparing a second visit. This is a verdict, not a recorded decision.
- **2026-12-26** - Team picked Pakka (freelancer extra-work approvals, idea W5) to replace Dabba. Score 17 of 25 at the time. Not a health app.
- **2026-12-26** - Viability studies for the other 23 ideas finished (docs/ideas/viability-money-health.md and docs/ideas/viability-community-work.md). No idea earned a clear "build".
- **2026-12-26** - Kabir's baseline on Parchi is done. Found: storage of family records is crowded in India and free from the government; no Indian app found doing the full before-and-after visit loop; closest is Aumi Care; abroad, Kin does it free. No app was installed or tested.
- **2026-12-26** - Lekha created this log from the orchestrator's facts and from docs/ideas/backlog.md.
- **2026-12-26** - Added Lekha (scribe, Haiku) to the team.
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

- Docker images were never built (no Docker service here).
- systemd, nginx, Caddy and HTTPS: not checked.
- Real phones, printers and screen readers: not checked. The 360 px check was a browser check only.
- No AI code exists yet.
- The 360 px and browser checks do not replace Tara's and Kara's reviews, which are still running.

### Open findings and issues (current)

- SmritiCare: medicine step is far too long on a phone (dose boxes stacked). Fix planned.
- VachanDesk: client statement says "Noted by you" to the client. Fix planned.
- VachanDesk: the approval stamp in the app still reads PAKKA. Not yet fixed; no fix recorded.
- Both apps: Tara and Kara reviews running; results not recorded.
- Draft pull requests for SmritiCare and VachanDesk: links not recorded.
- Repo rules conflict: `.claude/foundry.md` still names Antigravity (agy) as developer and requires a reviewer from a different vendor. The sponsor's Claude-only instruction means developer, QA and security are all Claude. Not changed in the repo.
- SmritiCare's privacy, consent and deletion wording has not had a lawyer's review.
- Neither name's trademark has been checked.
- Aumi Care, Ayu and Trackdr have not been installed or tested on a phone.

### Earlier gaps (kept as history; some are superseded)

- No product code had been written for Parchi or Pakka at the time of earlier entries. Superseded: core apps are now built on the branches above.
- Mockups were checked at 360 px and for colour contrast, not in a real browser preview, and not reviewed by QA or security at that time. Superseded in part by the browser check above; QA and security reviews still running.
- The earlier Parchi and Pakka branches (feat/parchi-doctor-visit-file and feat/pakka-extra-work-approvals) were committed locally but not pushed to GitHub at that time. Push status of the new branches: not recorded.
- Draft pull request #3 has no automated checks, because the repo has none.
- Pakka's rivals (free approval links and Trackdr) were found by search. Whether they were installed or tested is not recorded.
- Pakka's price (2,999 rupees a year) and the 5-of-20 prepay test are suggestions. Whether the agency test has been run is not recorded.
- The team's earlier claim to the sponsor that no rupee-priced tool existed for Pakka was wrong. Corrected in the Log entry above.
- Parchi's competitors Aumi Care and Ayu were not installed or tested.
- Parchi's Parchaa name conflict: resolved by the rename to SmritiCare.
- Author and reviewer are both Claude, so review is less independent than the original two-vendor rule.
- Page fetches were blocked during research. Evidence for all 24 ideas is from search summaries only.
- The first launch of three agents failed with a blank error (recovered by relaunch). Cause not recorded.
