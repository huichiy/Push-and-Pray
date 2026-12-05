# Design Q&A Log

Every question asked while grilling the idea (2026-12-04 to 2026-12-05), the recommended answer, what the team decided, and where the decision now lives. Terms are defined in [GLOSSARY.md](../../GLOSSARY.md).

**Status:** ✅ decided · ✏️ decided, later refined by another question · 🔁 replaced by a later decision

Question numbers are kept as asked. Some questions were re-asked in a later round; they appear once here, with the final answer.

## Before grilling: repo setup

| # | Question | Answer | Status |
|---|---|---|---|
| S1 | One branch for all docs, or one branch per person? | Neither: docs in `docs/` on the working branch; short-lived `feat/*` branches per task | ✏️ S2 |
| S2 | Add an integration branch? | Yes: `feat/*` → `dev` → PR → `main` | ✅ |
| S3 | Protect `main` so changes land only through a PR? | Yes: PR required, 0 approvals, applies to admins, no force-push or delete | ✅ |
| S4 | Put idea and hackathon rules into `docs/` on `dev`? | Yes: `docs/idea.md`, `docs/rules.md` | ✅ |
| S5 | Branch for discussing the idea? | Yes: `discuss/idea` from `dev` | ✅ |
| S6 | Add the third teammate to the repo? | Yes: `wongkaishen` is a collaborator | ✅ |

## Round 1: shape of the product

| # | Question | Recommended | Answer | Status / where |
|---|---|---|---|---|
| Q1 | Does the Reviewer see only Escalations (A), or approve every quote (B)? | A | A | ✅ [ADR 0001](../adr/0001-escalation-only-review.md) |
| Q2 | Demo one industry only: metal fabrication? | Yes | Yes | ✏️ Q27/Q42 add conveyor parts |
| Q3 | Escalate-or-not decided by fixed rules, not by the LLM? | Yes | Yes | ✏️ Q65: [ADR 0005](../adr/0005-core-agent-judges-code-guards.md) supersedes [ADR 0002](../adr/0002-deterministic-policy-rules.md) |
| Q4 | How do RFQs come in: dashboard upload or real email/WhatsApp? | Dashboard upload | (asked what an RFQ is) | 🔁 re-asked as Q8 |
| Q5 | Drop "any agent that needed or add on" for the day? | Yes | Yes | ✅ |
| Q6 | Who approves: staff + owner (A), Boss (B), or one neutral **Reviewer** role (C)? | C | C | ✅ GLOSSARY: Reviewer |
| Q7 | Tech stack: Python + FastAPI + SQLite + Streamlit? | Yes | Next.js instead of Streamlit; Supabase instead of SQLite (pgvector for RAG) | ✏️ Q9 |

## Round 2: stack, RAG, outcomes, rules

| # | Question | Recommended | Answer | Status / where |
|---|---|---|---|---|
| Q8 | RFQ intake via dashboard, not real channels? | Yes | Telegram | 🔁 Q38: Customer uses a website avatar; Telegram is internal |
| Q9 | Full-stack Next.js (A) or Next.js + Python FastAPI (B)? | A | B (team of 3) | ✅ |
| Q10 | RAG only for matching parts; prices via SQL? | Yes | Later | 🔁 re-asked as Q26 |
| Q11 | Routine Quotation goes out automatically (A) or waits for a click (B)? | A | A | ✏️ Q21, then Q38 |
| Q12 | First five Policy Rules (unknown part, low margin, price spike, missing field, rush deadline)? | Yes | Yes | ✅ [policy-rules.md](../trust-layer/policy-rules.md) PR-01–PR-05 |
| Q13 | Escalation Report: failed rules, cost breakdown, chart, Reviewer actions? | Yes | Yes | ✅ [escalation-report.md](../trust-layer/escalation-report.md) ER-1–ER-4 |
| Q14 | Use **Customer**, not Client? | Yes | Yes (Customer = outside buyer, never staff) | ✅ GLOSSARY: Customer |
| Q15 | Record Q1 and Q3 as ADRs? | Yes | (asked what an ADR is) | 🔁 re-asked as Q18 |

## Round 3: more rules, more report, agent roles

| # | Question | Recommended | Answer | Status / where |
|---|---|---|---|---|
| Q16 | Add rules: high value, inconsistent with history, suspicious instruction? | Yes | Yes; list all rules in an md file | ✅ PR-06–PR-08 |
| Q17 | Add report sections: RFQ vs extraction, suggested fix, decision log? | Yes | Yes; list in an md file | ✅ ER-5–ER-7 |
| Q18 | Write ADR 0001 and 0002? | Yes | Yes | ✅ `docs/adr/` |
| Q19 | Sales Agent faces the Customer, Cost Agent faces the ERP, Policy Check is plain code? | Yes | Yes, no extra agents | ✏️ Q65 adds a Core Agent |
| Q20 | Backend reads ERP tables through a read-only database role? | Yes | Yes | ✅ |

## Round 4: Telegram as the Customer channel (later replaced)

| # | Question | Recommended | Answer | Status / where |
|---|---|---|---|---|
| Q21 | Send routine Quotations back in the Customer's Telegram chat? | Yes | Yes; restrict what Customers can ask | 🔁 Q38 |
| Q22 | On Escalation, send the Customer a holding reply without internal reasons? | Yes | Yes | 🔁 Q44 status link |
| Q23 | Reviewer decides on the dashboard; Telegram only notifies (A)? | A | A | ✏️ Q40 |
| Q24 | Telegram bot: long polling or webhook? | Long polling | Later; "we deploy, does polling still work?" | 🔁 Q36: bot only sends, so neither is needed |
| Q25 | Run all rules every time and list every failure? | Yes | Yes | ✅ policy-rules.md intro |
| Q26 | RAG (pgvector) only for Part Match; prices via SQL? | Yes | Yes | ✅ GLOSSARY: Part Match |

## Round 5: what Customers can ask

| # | Question | Recommended | Answer | Status / where |
|---|---|---|---|---|
| Q27 | What does the factory make: sheet metal only (A), plus conveyor parts (B), or full conveyor systems (C)? | B | "Can we input the SKF PDF?" | ✅ via Q42: B with bought-out items |
| Q28 | Sales Agent first decides whether a message is an RFQ; off-topic gets a polite reply? | Yes | Yes | ✅ GLOSSARY: Off-topic Message |
| Q29 | `/start` shows an example RFQ format, but free-form is still accepted? | Yes | Yes | 🔁 Q38 (no Customer Telegram); the avatar greeting can reuse the example |
| Q30 | Missing field: ask the Customer once before escalating? | A (ask once) | Yes | ✏️ Q34 |

## Round 6: pricing and evaluation

| # | Question | Recommended | Answer | Status / where |
|---|---|---|---|---|
| Q31 | Price: always cost-plus (A), or reuse the Reference Quote price and recalculate margin (B)? | B, 25% standard margin | B | ✅ [ADR 0003](../adr/0003-reuse-reference-quote-price.md) |
| Q32 | Evaluation Set of ~20 RFQs, scored on the decision, run from a page? | Yes | Yes | ✅ GLOSSARY: Evaluation Set |

## Rounds 7–8: details

| # | Question | Recommended | Answer | Status / where |
|---|---|---|---|---|
| Q33 | "Similar quantity" for a Reference Quote = 0.5x to 2x? | Yes | Yes | ✅ GLOSSARY, ADR 0003 |
| Q34 | Clarification timeout: escalate after 30 min with no reply? | Yes | Revised: ask live in the conversation; escalate if the Customer leaves | ✏️ Q64: Customer leaving → Parked RFQ |
| Q35 | Record Q31 as ADR 0003? | Yes | Yes | ✅ ADR 0003 |
| Q36 | Deploy: Next.js on Vercel, FastAPI on a platform chosen on site; bot only sends? | Yes | Yes | ✅ |
| Q37 | PR-03 Price spike also checks bought-out items (e.g. SKF bearings)? | Yes | Yes | ✅ PR-03 |

## Round 9: new vision (avatar website, internal Telegram)

| # | Question | Recommended | Answer | Status / where |
|---|---|---|---|---|
| Q38 | Who uses the avatar website: Customer (A), staff (B), or both (C)? | A | A | ✅ idea.md Approach |
| Q39 | Keep Escalation; pitch as human-on-the-loop? | Yes | Yes | ✅ idea.md Approach |
| Q41 | Build the core with a text chat box first; avatar + voice only if the core passes by 2:30 PM? | Yes | Yes | ✅ idea.md Approach |
| Q42 | SKF PDF only as one-off seed data (10–20 bearings, synthetic prices, PDF not committed)? | Yes | Yes | ✅ GLOSSARY: Bought-out Item |

## Round 10: website flow and staff side

| # | Question | Recommended | Answer | Status / where |
|---|---|---|---|---|
| Q40 | Telegram notifies staff of every Escalation (🔴) and every Quotation sent (🟢)? | Yes | Yes | ✅ idea.md Approach |
| Q43 | Avatar asks for company name and email at the start? | Yes | Yes | ✅ idea.md Approach |
| Q44 | Escalated Quotation reaches the Customer by status link (A), email (B), or both (C)? | A first, B if time | A | ✅ ER-4 |
| Q45 | One Next.js app: `/`, `/review`, `/evaluation`; no login for the demo? | Yes | Yes | ✅ |

## Round 11: build plan

| # | Question | Recommended | Answer | Status / where |
|---|---|---|---|---|
| Q46 | Mock ERP size and planted scenarios (SS304 +25%, SKF 6204-2RS1 +28%, demo Customer's RM 8.50 L-bracket quote)? | Yes | Yes | ✅ |
| Q47 | Split into three blocks (A Sales Agent + website, B Cost Agent + ERP, C Policy Check + review + Telegram + evaluation); agree the interface in the first 30 minutes? | Yes | Yes | ✅ |
| Q48 | Evaluation Set calls the backend API directly, not through the avatar? | Yes | Yes | ✅ |
| Q49 | Update the Approach section of `docs/idea.md`? | Yes | Yes | ✅ idea.md |

## Round 12: autonomy, adaptiveness, proof

Asked after the planning brief to show the agent is autonomous ("try to fix, then escalate"), adaptive (Learning Loops) and provably working (three-round evaluation), with the Avatar as its face. Docs updated as drafts: [idea.md](../idea.md), [policy-rules.md](../trust-layer/policy-rules.md), [GLOSSARY.md](../../GLOSSARY.md), [ADR 0004](../adr/0004-how-the-agent-learns.md) (proposed), [evaluation-plan.md](../evaluation-plan.md). Asked one at a time; ⏳ = open.

**Conflicts with earlier ✅ decisions found while drafting**, each reconciled by one of the questions below:

| Earlier decision | Conflict | Proposed reconciliation | Question |
|---|---|---|---|
| ADR 0002: fixed rules, LLM never decides | Learning changes rule behaviour | Rule logic stays code; only bounded parameters move, by fixed calculations; the LLM only proposes fixes | Q57, Q58 (ADR 0004) |
| ADR 0003: standard margin 25% | Loop b would make margin per-Customer (20–30%) | Cut the margin nudge today; ADR 0003 stands | Q56 |
| Q11 / ADR 0001: routine Quotations go out with no person | A fixed Draft Quote changes price or delivery without a Reviewer | Allowed only as a Customer choice in the conversation, inside a price cap | Q51 |
| Q34: Customer leaves Clarification → escalate | "Infer from Customer history" could quote on an unconfirmed guess | History is only a suggestion the Customer confirms; leaving still escalates | Q55 |
| Q46: SS304 +25% and SKF +28% are in the seed | The evaluation injects them in Round 3 | Seed starts flat for those; another spike (aluminium 5052) covers PR-03 in Round 1 | Q60 |
| ADR 0003: PR-07 never fires on a reused price | A PR-02/PR-03 re-price is not a reused price and trips PR-07 | PR-07 passes when the difference is explained by recorded cost changes | Q52 |
| Brief: "low stock → split delivery" | No stock rule or stock data exists (PR-01–PR-08, Q46) | Split delivery becomes PR-05's fix; add stock data, no new rule | Q53, Q54 |

| # | Question | Recommended | Answer | Status / where |
|---|---|---|---|---|
| Q50 | Accept the Must / Should / Could / Cut-first tiers for the day, with a minimal Learned Rule loop moved into Must? (Revised after "is it adaptive with or without the 8 rules?": fixed rules alone only react; at least one Learning Loop is needed for "adaptive".) | Yes | Yes | ✅ idea.md "Scope for the day", ADR 0004 |
| Q51 | Cap price-changing Fix Attempts at +15% over the Reference Quote (or first Draft Quote) price, applied only if the Customer accepts? | Yes | Delegated ("you decide"): recommended answer taken. The cap itself is not relaxed today; authority grows through Trust Thresholds (Q57) | ✅ policy-rules.md "Fix, re-check, then escalate" |
| Q52 | PR-07 passes when the price difference is explained (±2%) by recorded cost changes? | Yes | Delegated (Q68): recommended answer taken | ✅ PR-07 |
| Q53 | Extend the mock ERP with stock on hand and incoming supplier deliveries (contract price, ETA); the operational change is a supplier delay on the incoming SS304 delivery? | Yes | Delegated (Q68): recommended answer taken | ✅ PR-03, PR-05, evaluation-plan.md |
| Q54 | No new low-stock rule; split delivery is PR-05's Fix Attempt? | Yes | Delegated (Q68): recommended answer taken | ✅ PR-05 |
| Q55 | A value from Customer history is only a suggestion the Customer confirms; leaving still escalates (keeps Q34)? | Yes | Delegated (Q68): recommended answer taken | ✅ PR-04 |
| Q56 | Loop b keeps "remember the preferred option" and cuts the per-Customer margin nudge, so ADR 0003 stands? | Yes | Delegated (Q68): recommended answer taken | ✅ ADR 0004 |
| Q57 | Rule classes: Safety = PR-01, PR-06, PR-08; Relaxable = PR-02, PR-07 with N = 3 unchanged approvals and a hard floor (margin ≥ 10%); the rest Fixable only? | Yes | Delegated (Q68): recommended answer taken | ✅ policy-rules.md, ADR 0004 |
| Q58 | A Learned Rule is active after one Reviewer edit, scoped to Customer + Policy Rule + part family, stored as an adjustment (e.g. +10% surcharge), never a frozen price, with undo? | Yes | Delegated (Q68): recommended answer taken | ✅ ADR 0004 |
| Q59 | Add ER-8 "Fix attempts tried" to the Escalation Report, and the Learned panel to `/review`? | Yes | Delegated (Q68): recommended answer taken | ✅ escalation-report.md |
| Q60 | Seed starts with SS304 and SKF flat, an aluminium 5052 +15% spike for Round 1, and the SS304/SKF spikes injected for Round 3 and the demo (changes Q46)? | Yes | Delegated (Q68): recommended answer taken | ✅ evaluation-plan.md |
| Q61 | Replay mode (cached LLM outputs per RFQ) for evaluation numbers; live mode for the demo? | Yes | Delegated (Q68): recommended answer taken | ✅ evaluation-plan.md |
| Q62 | Ownership: block B adds stock, incoming deliveries and the change injection; block C owns the Learning Loops, Learned panel and evaluation rounds; block A owns the Avatar conversation and states? | Yes | Delegated (Q68): recommended answer taken | ✅ idea.md "Who builds what" |
| Q63 | Accept ADR 0004 once Q56–Q58 are settled? | Yes | Delegated (Q68): recommended answer taken | ✅ ADR 0004 |
| Q64 | Goal raised: "solve any issue without any human". Problem statement says *trusted* to operate without *constant* oversight. Handle everything except decisions above the agent's authority (A), true zero-human incl. RM 50k+ and never-made parts (B), or keep as is (C)? | A | A | ✅ policy-rules.md "When a person is still needed"; PR-01 Decline vs escalate; PR-04 Parked RFQ (replaces Q34); PR-07 investigate first; PR-08 ignore + quote + notify. GLOSSARY: Decline, Parked RFQ |
| Q65 | Add a Core Agent as orchestrator and judge? It decides PR-01/04/07/08 and gives feedback for one round of reflection; PR-02/03/05/06 stay code Guardrails (A); the Core Agent decides all eight (B); or no Core Agent (C)? | A | A, plus: code versions of the rules are the backup when the LLM is offline or hits 429s; the four calculation rules use formula placeholders filled through a schema (zod suggested) from the quote and cost numbers | ✅ [ADR 0005](../adr/0005-core-agent-judges-code-guards.md); policy-rules.md "Checked by", "Safe Mode", "How Guardrails are defined"; GLOSSARY: Core Agent, Guardrail, Judgement Rule, Safe Mode |
| Q66 | Safe Mode details: 2 retries with backoff, then code fallbacks that escalate or park when in doubt (never Decline, never relax), Telegram notice on enter and exit; if every model call fails, Holding Reply + Parked RFQ? | Yes | Delegated (Q68): recommended answer taken | ✅ policy-rules.md "Safe Mode" |
| Q67 | Guardrail schema in Pydantic (the backend is Python, Q9), with formulas as named functions in code and only metric/inputs/operator/threshold/overrides as data; zod only if the Next.js side edits or shows the schema? | Yes | Yes: Pydantic, since the backend is Python | ✅ policy-rules.md "How Guardrails are defined", ADR 0005 |
| Q68 | Decide the remaining 13 open questions (Q52–Q63, Q66) by the recommended answers, so the team can start building? | Yes | Yes | ✅ all docs updated; veto any by number |
