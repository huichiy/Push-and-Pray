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
| Q3 | Escalate-or-not decided by fixed rules, not by the LLM? | Yes | Yes | ✅ [ADR 0002](../adr/0002-deterministic-policy-rules.md) |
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
| Q19 | Sales Agent faces the Customer, Cost Agent faces the ERP, Policy Check is plain code? | Yes | Yes, no extra agents | ✅ GLOSSARY: Sales Agent, Cost Agent |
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
| Q34 | Clarification timeout: escalate after 30 min with no reply? | Yes | Revised: ask live in the conversation; escalate if the Customer leaves | ✅ PR-04 |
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
