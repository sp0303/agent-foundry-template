# Viability: community (C1-C6) and work (W1-W6) ideas

Researched 2026-12-26 to pick one product to build beside SmritiCare.

**Evidence limits.** 18 web searches, read as search summaries. Direct page opening was tried on seven pages and six were blocked. The one that opened (SourceForge, for TOKENN) did not show the price quoted for TOKENN below. Prices are what sellers ask, not proof that buyers pay. No customer was interviewed.

## Ranking

| Rank | Idea | Score /25 | Assumed price | Break-even | Verdict |
|---|---|---|---|---|---|
| 1 | W5 Freelancer extra-work approvals | **17** (now 16, see correction) | ₹299/month | 20 customers | Maybe: pre-sell first |
| 2 | C2 Live queue for clinics and shops | **15** | ₹299/month | 20 | Maybe: only as a channel for SmritiCare |
| 3 | W4 Is my repair ready? | **15** | ₹199/month | 30 | No |
| 4 | W2 Home-tutor class and fee ledger | **14** | ₹99/month | 59 | No |
| 5 | C3 Water-tanker log | **14** | ₹499/month per society | 12 | No |
| 6 | C4 Weekend game roster | **13** | ₹99/month per organiser | 59 | No |
| 7 | W3 Attendance planner | **13** | ₹49 per 6-month semester | 711 payers | No |
| 8 | C1 Shared household register | **13** | ₹49/month per home | 119 | No |
| 9 | W6 Job-application memory | **12** | ₹99/month | 59 | No |
| 10 | C6 Who's bringing what | **11** | ₹49 per event | 119 events a month | No |
| 11 | C5 Lent-items register | **10** | ₹99 once | 59 new buyers a month | No |
| n/a | W1 Dabba (dropped, record only) | 16 | ₹499/month | 12 | Not a candidate |

Ties are broken by willingness to pay, then reachability. **Nothing earns a "build" on present evidence.** Only W5 is worth testing as a standalone business.

## Shared arithmetic

- **Fixed monthly cost:** server ₹600 + domain ₹83 (₹1,000 / 12) + 10 sponsor hours at ₹500 (₹5,000) = **₹5,683**.
- **Net per customer:** price × 0.98, after the 2% payment fee.
- **Break-even:** ₹5,683 / net, rounded up. It excludes build time, customer acquisition and tax.
- **Running cost:** cash is ₹683 plus the 2% fee. Support is the assumed minutes per customer per month at ₹500/hour.
- **All our prices, support minutes and acquisition costs are assumed.**
- **No paid APIs means no automatic WhatsApp or SMS.** The user must tap to send a link from their own WhatsApp. This hurts C2 and W4 most, because rivals automate it.
- Legal notes are assumptions, not researched advice.

| Idea | Support min/month | Cash at 100 | Support at 100 | Cash at 1,000 | Support at 1,000 |
|---|---|---|---|---|---|
| C1 | 2 | ₹781 | ₹1,667 | ₹1,663 | ₹16,667 |
| C2 | 10 | ₹1,281 | ₹8,333 | ₹6,663 | ₹83,333 |
| C3 | 10 | ₹1,681 | ₹8,333 | ₹10,663 | ₹83,333 |
| C4 | 3 | ₹881 | ₹2,500 | ₹2,663 | ₹25,000 |
| C5 (buyers/month) | 1 | ₹881 | ₹833 | ₹2,663 | ₹8,333 |
| C6 (events/month) | 1 | ₹781 | ₹833 | ₹1,663 | ₹8,333 |
| W1 | 10 | ₹1,681 | ₹8,333 | ₹10,663 | ₹83,333 |
| W2 | 5 | ₹881 | ₹4,167 | ₹2,663 | ₹41,667 |
| W3 | 0.5 | ₹700 | ₹417 | ₹847 | ₹4,167 |
| W4 | 8 | ₹1,081 | ₹6,667 | ₹4,663 | ₹66,667 |
| W5 | 5 | ₹1,281 | ₹4,167 | ₹6,663 | ₹41,667 |
| W6 | 2 | ₹881 | ₹1,667 | ₹2,663 | ₹16,667 |

At 1,000 customers, C2, C3 and W1 would need about 167 support hours a month, W4 133, and W2 and W5 83. One person cannot run the first four.

---

## 1. W5: Freelancer extra-work approvals (17/25)

> **Correction, 2026-12-26:** a later competitor check found free no-login approval tools
> (SignedScope, Wesorder, Taleef ChangeLink) and Trackdr, described as India-made. The "no dedicated
> tool priced in rupees" point below no longer holds. Differentiation drops from 3 to 2, so the
> score is **16/25**, level with M5. See `apps/vachandesk/docs/competitors.md`.

**What it is:** a link saying "this extra costs ₹X" that the client approves or declines.

- **Who pays:** small agencies and freelancers, ₹299/month (assumed). Tools abroad charge for this; no proof found that Indian buyers pay.
- **Competitors:**
  - [ScopePilot](https://www.capterra.com/p/10039934/ScopePilot/): $14.99/month, includes client-approved change orders, 0 reviews on Capterra.
  - [Docket](https://www.capterra.com/p/10048356/Docket/): from $79/month.
  - [ScopeLock](https://startupstash.com/top-freelance-scope-locking-and-contract-platforms/): $29 to $99/month; flags out-of-scope requests and drafts change orders.
  - [StayInScope](https://www.producthunt.com/products/stayinscope): change orders and e-signatures, with free options.
  - [Refrens](https://www.refrens.com/refrens-premium) (Indian invoicing): Essential ₹5,900/year, aimed at agencies and consultants. Listings disagree on its prices.
- **How they grow:** directory listings, Product Hunt and automatic drafting. Refrens uses a [free tier of 15 documents](https://makerstack.co/reviews/refrens-review/).
- **SWOT**
  - *Strengths:* one approved extra can repay the fee; every approval link shows the product to a potential buyer.
  - *Weaknesses:* a single feature; without SMS codes the proof is only a name, time and link.
  - *Opportunities:* no dedicated tool priced in rupees turned up; it matches the sponsor's interest in marketing agencies.
  - *Threats:* Refrens could add an approve button; a WhatsApp "ok, go ahead" is free.
- **Cost:** build M. Support moderate. Legal low to medium: store client contacts carefully and never call the record a contract.
- **Go to market:**
  - *First 10:* list 50 small agencies from [Clutch's India directory](https://clutch.co/in/agencies/digital-marketing/small-business?page=28). Message founders on LinkedIn, offer to total last month's unbilled extras, and ask for ₹299 upfront.
  - *Scale:* the approval links themselves, plus free change-request templates found through search.
  - *Acquisition cost:* ₹1,500 (3 sponsor hours, assumed), repaid in 5.1 months.
- **Break-even:** ₹5,683 / ₹293.02 = 19.4, so **20**. At ₹199 it is 30; at ₹499 it is 12.
- **Score:** willingness 3 (paid abroad, unproven here); reach 4 (agencies are publicly listed); retention 3 (used per project, easy to forget); differentiation 3 (rupee pricing and WhatsApp-first, but copyable); cost and risk 4 (little sensitive data).
- **Demand evidence:** thin. An [Ignition survey](https://www.marketingmag.com.au/change-makers/how-over-servicing-snowballs-for-marketing-agencies-with-ignitions-bronwyn-karaoglu/) found 92% of agency leaders had been asked for out-of-scope work, but it covered 22 agencies and was not Indian.
- **Verdict: maybe.** Build only if 5 of the first 20 agencies spoken to prepay (threshold assumed).

## 2. C2: Live queue for small clinics and shops (15/25)

- **Who pays:** clinics, ₹299/month (assumed). Several vendors publish rupee prices. Shops: no evidence found.
- **Competitors:**
  - [MedPrax OPD](https://www.getapp.com/all-software/a/medprax-opd/): free for one doctor and 150 visits a month, token queue included; then ₹399 and ₹999/month.
  - [OPDly](https://www.softwaresuggest.com/opdly): ₹499 to ₹1,199/month, billed yearly.
  - [TOKENN](https://slashdot.org/software/p/TOKENN/): ₹1 per patient, live wait time on WhatsApp.
- **How they grow:** free tier (MedPrax), first month free (OPDly), prepaid packs with no hardware (TOKENN).
- **SWOT**
  - *Strengths:* used every working day; the benefit is visible in the waiting room.
  - *Weaknesses:* no automatic WhatsApp; relies on the receptionist tapping "next".
  - *Opportunities:* a clinic could hand SmritiCare to every waiting patient.
  - *Threats:* a free rival already includes the queue; TOKENN costs little for low-volume clinics.
- **Cost:** build M. Support high: setup visits and clinic-hours uptime. Legal medium: patient names and phone numbers.
- **Go to market:** *first 10* by visiting single-doctor clinics in one neighbourhood. *Scale* through medical representatives and local clinic software resellers. *Acquisition* ₹2,000 (4 hours, assumed), repaid in 6.8 months.
- **Break-even:** ₹5,683 / ₹293.02 = 19.4, so **20**.
- **Score:** willingness 4 (published rupee prices); reach 3 (visits needed); retention 5 (daily use); differentiation 1 (weaker than rivals without messaging); cost and risk 2 (support-heavy, patient data).
- **Verdict: maybe,** but only as a free feature that brings patients to SmritiCare.

## 3. W4: Is my repair ready? (15/25)

- **Who pays:** phone, laptop and appliance repair shops, ₹199/month (assumed).
- **Competitors:**
  - [Kiwikit](https://slashdot.org/software/p/Kiwikit/): ₹1,499 for 3 months or ₹4,999/year; job cards, automatic WhatsApp updates and a tracking link.
  - [Quikpair](https://www.goodfirms.co/software/quikpair): ₹5,000/year; customers check status by ticket number.
  - [Neyodesk](https://www.goodfirms.co/software/neyodesk): ₹499/month.
  - [Weefix](https://sourceforge.net/software/product/Weefix): ₹2,499/year (2022).
- **How they grow:** software directories, short entry plans (Kiwikit), unlimited users (Neyodesk).
- **SWOT**
  - *Strengths:* clear benefit, fewer status calls; shops cluster in markets.
  - *Weaknesses:* status only, while rivals also do job cards and billing; staff must update every job.
  - *Opportunities:* shops too small for full software.
  - *Threats:* ₹199/month is ₹2,388/year, barely under Weefix's old listing; paper tags are free.
- **Cost:** build M. Support high, on site at first. Legal low: customer phone numbers.
- **Go to market:** *first 10* by walking one repair market. *Scale* through spare-parts wholesalers. *Acquisition* ₹1,000 (assumed), repaid in 5.1 months.
- **Break-even:** ₹5,683 / ₹195.02 = 29.1, so **30**.
- **Score:** willingness 3 (rupee prices exist, small budgets); reach 4 (clustered); retention 4 (daily jobs); differentiation 1 (rivals already do it and more); cost and risk 3 (support-heavy, low legal risk).
- **Verdict: no.** The market looks real, but ours is the smaller product.

## 4. W2: Home-tutor class and fee ledger (14/25)

- **Who pays:** tutors, ₹99/month (assumed). The core is free elsewhere.
- **Competitors:**
  - [TutorPe](https://www.goodfirms.co/software/tutorpe): core fee tracking and WhatsApp reminders "free forever".
  - [TutorTrack](https://gettutortrack.vercel.app/): free up to 20 students, in beta.
  - [TutorBook](https://play.google.com/store/apps/details?id=com.tutorbook.app): parent updates on WhatsApp; price not found.
  - [Classplus](https://www.capterra.in/software/208852/class-plus): from $16.95/month, for coaching institutes.
- **How they grow:** free core with paid AI and Pro tools (TutorPe).
- **SWOT**
  - *Strengths:* a monthly billing habit; parents see the product.
  - *Weaknesses:* a commodity; small earnings per tutor.
  - *Opportunities:* parents confirming each class, which did not appear in the rival summaries.
  - *Threats:* free rivals can copy that quickly.
- **Cost:** build M. Support moderate at fee time. Legal medium: children's names and attendance.
- **Go to market:** *first 10* through tutors in the sponsor's apartment and parent WhatsApp groups. *Scale* through parents passing it to other tutors. *Acquisition* ₹300 (assumed), repaid in 3.1 months.
- **Break-even:** ₹5,683 / ₹97.02 = 58.6, so **59**.
- **Score:** willingness 2 (free rivals); reach 3 (scattered, but parents connect them); retention 4 (monthly fees); differentiation 2 (one copyable feature); cost and risk 3 (children's data).
- **Verdict: no.**

## 5. C3: Water-tanker log for apartments (14/25)

- **Who pays:** the housing society, ₹499/month (assumed).
- **Competitors:**
  - [ApnaComplex Water Monitor](https://blog.apnacomplex.com/2015/12/25/announcing-water-monitor-by-apnacomplex-track-water-tanker-trips-and-consumption-in-your-apartment-complex): launched 2015; guards photograph each trip and [bills are matched to deliveries](https://commercial.apnacomplex.com/water-monitor). Price not found.
  - [ADDA](https://blog.ind.adda.io/?p=9481): meter photos at tanker entry and exit. Per-flat price [reported around ₹4 to ₹5/month](https://codingclave.com/blog/best-society-management-app-india-2026), unverified.
  - [NoBrokerHood](https://www.nobrokerhood.com/blog/water-supply-in-housing-societies/): tanker usage and cost tracking inside its society app.
- **How they grow:** by bundling tanker tracking into the full society app. ApnaComplex [now sells it under ANACITY](https://blog.apnacomplex.com/2024/03/18/manage-tankers-track-water-consumption-with-anacity).
- **SWOT**
  - *Strengths:* savings are easy to show; large complexes may take [300 to 500 tankers a month](https://blog.apnacomplex.com/2015/12/25/announcing-water-monitor-by-apnacomplex-track-water-tanker-trips-and-consumption-in-your-apartment-complex).
  - *Weaknesses:* depends on guards logging every trip; seasonal.
  - *Opportunities:* small societies with no society app.
  - *Threats:* already included in apps societies use; committees change yearly (assumed).
- **Cost:** build M. Support moderate to high, for guard training. Legal low; supplier disputes are possible.
- **Go to market:** *first 10* through management committees in tanker-dependent Bengaluru areas. *Scale* through resident federations and facility managers. *Acquisition* ₹3,000 (assumed), repaid in 6.1 months.
- **Break-even:** ₹5,683 / ₹489.02 = 11.6, so **12**.
- **Score:** willingness 2 (bundled elsewhere); reach 2 (committee sales); retention 4 (frequent deliveries); differentiation 2 (the backlog's 4 looks too high, given a 2015 rival); cost and risk 4 (little personal data).
- **Verdict: no.**

## 6. C4: Weekend game roster (13/25)

- **Who pays:** possibly the organiser, ₹99/month (assumed).
- **Competitors:**
  - [Spond](https://www.capterra.in/software/181253/spond): free team app with events and payments; India support unconfirmed.
  - [Hudle](https://apps.apple.com/ms/app/id1380053168): splits venue cost between friends.
  - [Playo](https://apps.apple.com/in/app/id1018786950): community and venue booking, commission-based.
  - [CricHeroes](https://apps.apple.com/us/app/id1222844050): scoring; Pro $9.99/month or $24.99/year on the US store.
- **How they grow:** venue bookings and commissions; CricHeroes sells Pro to players.
- **SWOT**
  - *Strengths:* each game brings about ten more users (assumed). *Weaknesses:* a WhatsApp poll nearly does the job.
  - *Opportunities:* an automatic waitlist when someone drops out. *Threats:* booking apps can give this away.
- **Cost:** build S. Support low. Legal low if we never hold money.
- **Go to market:** *first 10* by meeting organisers at two or three turfs at the weekend. *Scale* through turf owners. *Acquisition* ₹200 (assumed), repaid in 2.1 months.
- **Break-even:** ₹5,683 / ₹97.02 = 58.6, so **59**.
- **Score:** willingness 2 (players buy scoring, not rosters); reach 3 (turfs); retention 3 (weekly until the group fades); differentiation 1 (free tools); cost and risk 4 (simple).
- **Verdict: no.**

## 7. W3: Attendance-shortage planner (13/25)

- **Who pays:** almost nobody. Students can get it free. Assumed ₹49 a semester.
- **Competitors:** [onlineresult.in](https://onlineresult.in/tools/attendance-calculator/btech) and [Toolisky](https://toolisky.com/attendance-percentage-calculator-india), free calculators; [BunkBar](https://apps.apple.com/us/app/bunkbar/id6760284757), an iOS app with a recovery planner, price not found.
- **How they grow:** onlineresult.in publishes separate search pages for individual colleges and boards.
- **SWOT**
  - *Strengths:* frequent use; spreads by word of mouth. *Weaknesses:* simple arithmetic; no budget.
  - *Opportunities:* audience building. *Threats:* college portals can show the same number.
- **Cost:** build S. Support very low. Legal low; avoid promoting skipped classes.
- **Go to market:** *first 10* in one college's class groups. *Scale* through student ambassadors. *Acquisition* ₹100 per payer (assumed), more than the ₹48 a semester brings in.
- **Break-even:** ₹49 × 0.98 / 6 = ₹8.00 a month; ₹5,683 / ₹8.00 = 710.1, so **711** payers. At 2% conversion (assumed) that is 35,550 users, beyond the planned server size.
- **Score:** willingness 1 (free everywhere); reach 4 (campus groups); retention 3 (ends each term); differentiation 1 (many clones); cost and risk 4 (tiny build, needs volume).
- **Verdict: no.**

## 8. C1: Shared household register (13/25)

- **Who pays:** nobody likely, because free apps cover it. Assumed ₹49/month.
- **Competitors:** [ApnaStaff](https://mwm.ai/apps/apnastaff/6761162442), completely free; [AttendAssist](https://devravik.github.io/attendassist/maid-attendance-app/), free, offline, no ads; [HelperTrack](https://helpertrack-site.pages.dev/), free for one helper.
- **How they grow:** free apps; Hindi (HelperTrack).
- **SWOT**
  - *Strengths:* daily use. *Weaknesses:* no money in it; daily entry is a chore.
  - *Opportunities:* a register shared between flatmates. *Threats:* free rivals; a calendar on the fridge.
- **Cost:** build S. Support low. Legal low to medium: it records a helper who may not know.
- **Go to market:** *first 10* in the sponsor's apartment group. *Scale* through society groups. *Acquisition* ₹100 (assumed), repaid in 2.1 months.
- **Break-even:** ₹5,683 / ₹48.02 = 118.4, so **119**.
- **Score:** willingness 1 (free rivals); reach 3 (society groups); retention 4 (daily); differentiation 1 (commodity); cost and risk 4 (simple).
- **Verdict: no.**

## 9. W6: Job-application memory (12/25)

- **Who pays:** a few active job seekers, ₹99/month (assumed).
- **Competitors:** [Teal](https://www.tealhq.com/post/teal-vs-huntr), unlimited free tracking, Teal+ $29 for 30 days; [Huntr](https://help.huntr.co/en/articles/10714568-plan-types-and-pricing), free to 100 jobs, Pro $40/month. An Indian equivalent was not found.
- **How they grow:** free tracking that leads to paid résumé tools.
- **SWOT**
  - *Strengths:* clear need when a recruiter calls. *Weaknesses:* manual entry; success ends the subscription.
  - *Opportunities:* salary quoted and notice period for Indian calls. *Threats:* tracking is already free.
- **Cost:** build S to M. Support low. Legal medium: salary and employer details.
- **Go to market:** *first 10* from job-seeker groups and recently laid-off LinkedIn contacts. *Scale* through placement trainers. *Acquisition* ₹200 (assumed), repaid in 2.1 months of a job hunt of about 3 (assumed).
- **Break-even:** ₹5,683 / ₹97.02 = 58.6, so **59** at any one time, or about 20 new payers every month.
- **Score:** willingness 2 (paid abroad for résumés, not tracking); reach 3 (online groups); retention 2 (short-lived); differentiation 1 (free leaders); cost and risk 4 (light).
- **Verdict: no.**

## 10. C6: Who's bringing what (11/25)

- **Who pays:** nobody at home; events are rare. Assumed ₹49 per event.
- **Competitors:** [SignUpGenius](https://www.capterra.com/p/135392/SignUpGenius/pricing/), free with ads, Premium from $11.99/month; [Perfect Potluck](https://getzelos.com/apps-for-sign-up-sheets), free, no ads.
- **How they grow:** SignUpGenius uses an ad-supported free tier, potluck guides and paid plans.
- **SWOT**
  - *Strengths:* every guest sees it. *Weaknesses:* used a few times a year.
  - *Opportunities:* festival and office events. *Threats:* a WhatsApp list is enough.
- **Cost:** build S. Support very low. Legal low.
- **Go to market:** *first 10* with housing-society festival committees. *Scale* through guest links. *Acquisition* ₹50 (assumed) against ₹48 per event.
- **Break-even:** ₹5,683 / ₹48.02 = 118.4, so **119 paid events a month**.
- **Score:** willingness 1 (free); reach 3 (guest links); retention 1 (rare); differentiation 1 (none); cost and risk 5 (trivial).
- **Verdict: no.**

## 11. C5: Lent-items register (10/25)

- **Who pays:** very few, once. Assumed ₹99 one-time.
- **Competitors:** [LendLog](https://play.google.com/store/apps/details?id=com.lendlog.app), 3 items free, then a one-time unlock; [Lent & Borrowed](https://apps.apple.com/us/app/lent-borrowed/id428750350), $0.99; [Lendmeme](https://apps.apple.com/by/app/lendmeme/id1506068081), free, sends a polite reminder message.
- **How they grow:** not found beyond store listings.
- **SWOT**
  - *Strengths:* cheap to build. *Weaknesses:* people forget the app too.
  - *Opportunities:* small club or office libraries. *Threats:* free apps and phone notes.
- **Cost:** build S. Support very low. Legal low.
- **Go to market:** *first 10* from a local book club. *Scale:* none found. *Acquisition* ₹50 (assumed) against ₹97 once.
- **Break-even:** ₹5,683 / ₹97.02 = 58.6, so **59 new buyers every month**.
- **Score:** willingness 1 (one-time, tiny); reach 2 (no natural channel); retention 1 (rare); differentiation 1 (even the polite nudge exists); cost and risk 5 (trivial).
- **Verdict: no.**

## W1: Dabba, for the record only (16/25)

- **Who pays:** tiffin kitchens, ₹499/month (assumed).
- **Competitors:** [Bharat Tiffin](https://bharat-tiffin.vercel.app/faq), ₹999 to ₹5,999/month; [Indian Mesh](https://www.techjockey.com/detail/indiamesh-tiffin-management-system), from ₹30,000/year. Growth: Bharat Tiffin discounts the first month.
- **SWOT:** *S* daily use. *W* heavy support. *O* undercutting ₹999. *T* existing rupee-priced rivals.
- **Cost:** build M; support high; legal low.
- **Go to market:** *first 10* by visiting kitchens near hostels; *scale* through customer referrals; *acquisition* ₹1,500 (assumed), repaid in 3.1 months.
- **Break-even:** ₹5,683 / ₹489.02 = 11.6, so **12**.
- **Score:** willingness 4 (rupee prices); reach 3 (visits); retention 5 (daily); differentiation 1 (features exist); cost and risk 3 (support).
- **Verdict:** none; dropped by the sponsor. Would have ranked second.
