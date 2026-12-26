# Project log

Kept by Lekha (project scribe). Last updated 2026-12-26.
Facts only: each line comes from the orchestrator's message or from a file in the repo.
"Not recorded" means the source did not say.

## Status

| Work item | Owner | State | Link |
|---|---|---|---|
| Parchi: technical plan | Arjun (architect, Opus) | running | not recorded |
| Parchi: design | Sparsha (UX/UI, Sonnet) | running | not recorded |
| Parchi: go-to-market plan | Meera (marketing strategist, Sonnet) | running | not recorded |
| Viability scores, 23 other ideas: money and health | analyst (not named in source) | running | docs/ideas/viability-money-health.md |
| Viability scores, 23 other ideas: community and work | analyst (not named in source) | running | docs/ideas/viability-community-work.md |
| Parchi: competitor baseline | Kabir (competitor analyst, Sonnet) | done | not recorded |
| Idea backlog (24 ideas) | four research agents | done | docs/ideas/backlog.md |
| Second app: choose from viability scores (not a health app) | team | planned | - |
| Parchi: build | team (developer on Sonnet) | planned | - |
| Parchi: review by Tara (QA, Opus) and Kara (security, Opus), plus real browser check | team | planned | - |
| Parchi: draft pull requests | team | planned | - |
| Weekly competitor check | Kabir | planned | - |
| Lekha (scribe, Haiku): this log | Lekha | done | docs/project-log.md |
| Dabba (tiffin service) | - | dropped by sponsor | docs/ideas/backlog.md (W1) |

Model notes: agents already running keep their original model. Opus: Arjun, Tara, Kara.
Sonnet: Kabir, Meera, Sparsha, Vihaan, Ira and the developer. Lekha: Haiku.

## Waiting on the sponsor

1. Install Aumi Care and Ayu on an Indian phone, and try one full visit in each.
2. Server details, to be given later and before any deployment. The sponsor reviews before any deployment.

## Decisions

Newest first. "Sponsor" means the sponsor made the decision. "Team" means the team made it on the sponsor's behalf.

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

- **2026-12-26** - Lekha created this log from the orchestrator's facts and from docs/ideas/backlog.md.
- **2026-12-26** - Added Lekha (scribe, Haiku) to the team.
- **2026-12-26** - Parchi additions: prescription photo during wrap-up; wrap-up text for WhatsApp; interface text kept in one place so Hindi can be added later.
- **2026-12-26** - Kabir's baseline on Parchi is done. Found: storage of family records is crowded in India and free from the government; no Indian app found doing the full before-and-after visit loop; closest is Aumi Care; abroad, Kin does it free. No app was installed or tested.
- **2026-12-26** - Cheaper models assigned (see Decisions).
- **2026-12-26** - Sponsor asked for a continuous competitor watcher. Meera and Kabir added as permanent roles.
- **2026-12-26** - Sponsor asked for marketing, viability, SWOT, costs, go-to-market and onboarding for every idea. Two analysts started scoring the other 23 ideas.
- **2026-12-26** - Team changed Parchi to one hosted service for many families.
- **2026-12-26** - First launch of three agents failed with a blank error. Relaunched successfully.
- **2026-12-26** - Four research agents returned 24 ideas (docs/ideas/backlog.md). Page fetches were blocked; evidence is from search summaries only.
- **2026-12-26** - Sponsor approved Parchi and dropped Dabba.
- **2026-12-26** - Sponsor set the rules: Claude agents only for code; find daily-life problems; build two apps from different genres end to end; sponsor reviews before any deployment.

## Known gaps

- Nothing is pushed to GitHub yet.
- No product code has been written yet.
- Author and reviewer are both Claude, so review is less independent than the original two-vendor rule.
- The project rules in `.claude/foundry.md` still name Antigravity (agy) as the developer and require a reviewer from a different vendor. The sponsor's Claude-only instruction conflicts with these rules. Not changed here.
- Page fetches were blocked during research. Evidence for all 24 ideas is from search summaries only.
- Parchi's competitors were not installed or tested. Aumi Care and Ayu are waiting on the sponsor.
- Viability scores for 23 ideas are not finished. Second app not yet chosen.
- The first launch of three agents failed with a blank error (recovered by relaunch). Cause not recorded.
