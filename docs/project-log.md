# Project log

Kept by Lekha (project scribe). Last updated 2026-12-26.
Facts only: each line comes from the orchestrator's message or from a file in the repo.
"Not recorded" means the source did not say.

## Status

| Work item | Owner | State | Link |
|---|---|---|---|
| Draft pull request #3: new roles, model settings, idea research | not recorded | done (pushed; draft) | https://github.com/sp0303/agent-foundry-template/pull/3 |
| Parchi: technical plan | Arjun (architect, Opus) | running | not recorded |
| Parchi: design (mockup, not a working app) | Sparsha (UX/UI, Sonnet) | done | branch not recorded |
| Parchi: go-to-market plan | Meera (marketing strategist, Sonnet) | done | apps/parchi/docs/go-to-market.md on branch feat/parchi-doctor-visit-file |
| Parchi: competitor baseline | Kabir (competitor analyst, Sonnet) | done | not recorded |
| Parchi: build | team (developer on Sonnet) | planned | - (no app code yet) |
| Parchi: review by Tara (QA, Opus) and Kara (security, Opus), plus real browser check | team | planned | - |
| Parchi: draft pull requests | team | planned | - |
| Pakka: chosen as second app (replaces Dabba) | team | done | - |
| Pakka: competitor check | Kabir (competitor analyst, Sonnet) | done | apps/pakka/docs/competitors.md on branch feat/pakka-extra-work-approvals |
| Pakka: design (mockup, not a working app) | Sparsha (UX/UI, Sonnet) | done | branch not recorded |
| Pakka: go-to-market plan | Meera (marketing strategist, Sonnet) | done | apps/pakka/docs/go-to-market.md on branch feat/pakka-extra-work-approvals |
| Pakka: build | team | planned (waiting on sponsor) | - |
| Pakka: test with agencies (5 of 20 prepay) | team | planned (waiting on sponsor) | apps/pakka/docs/go-to-market.md |
| Viability scores, 23 other ideas: money and health | analyst (not named in source) | done | docs/ideas/viability-money-health.md |
| Viability scores, 23 other ideas: community and work | analyst (not named in source) | done | docs/ideas/viability-community-work.md |
| Idea backlog (24 ideas) | four research agents | done | docs/ideas/backlog.md |
| Weekly competitor check | Kabir | planned | - |
| Lekha (scribe, Haiku): this log | Lekha | done | docs/project-log.md |
| Dabba (tiffin service) | - | dropped; replaced by Pakka | docs/ideas/backlog.md (W1) |

Model notes: agents already running keep their original model. Opus: Arjun, Tara, Kara.
Sonnet: Kabir, Meera, Sparsha, Vihaan, Ira and the developer. Lekha: Haiku.

## Waiting on the sponsor

1. Decide whether to build Pakka now, or test it with agencies first. Meera's plan asks for a test this week using the mockup.
2. Decide whether "Claude writes the code" should become the shared rule for all projects.
3. Check the Parchi name. A health-tech company called Parchaa exists.
4. Have a lawyer review Parchi's privacy policy, consent and deletion wording before strangers use it.
5. Install Aumi Care and Ayu on an Indian phone, and try one full visit in each.
6. Server details, to be given later and before any deployment. The sponsor reviews before any deployment.

## Decisions

Newest first. "Sponsor" means the sponsor made the decision. "Team" means the team made it on the sponsor's behalf.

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

- **2026-12-26** - Arjun's Parchi technical plan is still running. No app code exists yet for Parchi or Pakka.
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

- No product code has been written for Parchi or Pakka. Only plans and mockups exist. Mockups were checked by the orchestrator at 360 px and for colour contrast, not in a real browser preview, and not reviewed by QA or security (none recorded).
- The app branches (feat/parchi-doctor-visit-file and feat/pakka-extra-work-approvals) are committed locally but not pushed to GitHub.
- Draft pull request #3 has no automated checks, because the repo has none.
- Pakka's rivals (free approval links and Trackdr) were found by search. Whether they were installed or tested is not recorded.
- Pakka's price (2,999 rupees a year) and the 5-of-20 prepay test are suggestions. No agency has been tested yet.
- The team's earlier claim to the sponsor that no rupee-priced tool existed for Pakka was wrong. Corrected in the Log entry above.
- Parchi's competitors Aumi Care and Ayu were not installed or tested. Waiting on the sponsor.
- Parchi's technical plan is still running. The Parchaa name conflict is not checked. The privacy policy has not had a lawyer's review.
- Author and reviewer are both Claude, so review is less independent than the original two-vendor rule.
- The project rules in `.claude/foundry.md` still name Antigravity (agy) as the developer and require a reviewer from a different vendor. The sponsor's Claude-only instruction conflicts with these rules. Not changed here.
- Page fetches were blocked during research. Evidence for all 24 ideas is from search summaries only.
- The first launch of three agents failed with a blank error (recovered by relaunch). Cause not recorded.
