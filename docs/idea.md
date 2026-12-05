# Idea: Trustworthy Autonomous Quotation Agent

## 1. Stakeholder

Admin and sales staff at Malaysian SME manufacturers (job shops, metal fabrication, packaging) who handle customer requests for quotation, often one person covering several companies, using legacy ERP systems such as AutoCount.

## 2. Challenge

Quoting is slow, manual and error-prone. Each request arrives in a different format (email, PDF, WhatsApp photo of a drawing), and staff must dig through a clunky ERP for past quotes, material costs and margins before replying. Existing AI tools can answer questions, but they can't be trusted to run this process on their own: they fail silently on missing data, ignore changes such as a material price spike, and give no signal about when a human should step in. So the work stays manual and customers wait days.

## 3. Result

Most routine requests get an accurate draft quotation within minutes with no human involvement, while unusual or risky ones are reliably escalated with a clear reason. Staff move from doing every quote by hand to reviewing only the exceptions, and every number the agent produces can be traced back to its source data.

## 4. Approach

We will build an autonomous quotation agent on OpenAI models, using Codex throughout the build.

**Autonomous with a human on the loop, improving from feedback. The agent thinks and learns in the backend; the avatar makes it visible.** It quotes routine RFQs on its own, tries to fix problems before asking anyone, and escalates only when no fix passes. Staff watch on Telegram and step in only on Escalations, and every decision they make teaches the agent something, within bounds they can see and undo. We do not claim it needs no human ever, or that it works in any environment: it works inside the rules, data and bounds written down in this repo. Terms are defined in [GLOSSARY.md](../GLOSSARY.md).

- **Customer channel:** the Customer only ever deals with the agent through the **Avatar** on our website (Q38); see [The Avatar](#the-avatar) below.
- **Intake (Sales Agent):** multimodal extraction of specs, quantities and deadlines from messy RFQs (text, PDFs, drawing photos), with a confidence per field. Off-topic messages get a reply, not a quote.
- **Tools (Cost Agent):** read-only access to a mock ERP on Supabase (synthetic data modelled on a real SME metal fabricator: sheet metal and conveyor parts, bought-out items such as SKF bearings) for past quotes, BOM and material costs. Vector search matches the Customer's description to an ERP part; every price is then read from that part by SQL. Repeat orders reuse the Reference Quote price and recalculate margin on today's costs ([ADR 0003](adr/0003-reuse-reference-quote-price.md)).
- **Agents:** a **Core Agent** orchestrates the **Sales Agent** (faces the Customer) and the **Cost Agent** (faces the ERP), reviews their work and sends it back with feedback for one round of reflection ([ADR 0005](adr/0005-core-agent-judges-code-guards.md)).
- **Trust layer (core focus): fix, re-check, then escalate.** Eight Policy Rules decide whether a Draft Quote may go out ([policy-rules.md](trust-layer/policy-rules.md)): the Core Agent judges the four that need judgement (unknown part, unsure field, unexplained price, suspicious instruction), and four arithmetic **Guardrails** in code (margin, price spike, deadline, order value) are the last gate, defined by a schema filled from the quote's numbers. If the model is down or rate-limited, **Safe Mode** swaps in code versions of the judgement rules, so no RFQ is ever decided by nobody. When one fails, the agent makes a bounded **Fix Attempt** (re-price within a cap, hold the price with a later delivery, split delivery, ask the Customer) and checks every rule again. The agent chooses its own tools and steps; only the final "send" is gated. **Humans are notified, not needed, except for decisions above the agent's authority** (orders above RM 50,000, a plausible part we have never made, a price inconsistency it cannot explain), **and that authority grows as it earns trust** (Q64). It declines work we don't do, ignores attempts to steer its price, and pauses when a Customer walks away, all without a person. Safety Rules never relax. A full audit trail links every figure to its data rows.
- **Adaptation: learning without model training.** Three **Learning Loops** turn outcomes into bounded, visible changes ([ADR 0004](adr/0004-how-the-agent-learns.md), draft): **Learned Rules** from Reviewer edits, **Customer outcomes** (preferred options), and **Trust Thresholds** that relax a rule for a scope after repeated unchanged approvals. The agent also reacts to changed conditions: price spikes, supplier delays, missing ERP records, unfamiliar formats and instructions hidden in an RFQ.
- **Staff side:** a Telegram group notified of every Quotation sent, every Escalation, and every case the agent handled on its own that staff should know about (a Decline, an ignored price instruction); Reviewers decide Escalations on `/review` with an Escalation Report ([escalation-report.md](trust-layer/escalation-report.md), [ADR 0001](adr/0001-escalation-only-review.md)) and a **Learned panel** listing everything the agent has learned, with an undo.
- **Evaluation:** the Evaluation Set run in three rounds (cold start → after scripted feedback → after an environment change), showing escalations going down while accuracy holds and safety bypasses stay at zero ([evaluation-plan.md](evaluation-plan.md)).

### Why this is not just automation

| | What it means | Example from our scenario |
|---|---|---|
| **Automation** | Fixed steps, the same every time; stops or fails when something unexpected happens | Copy the last quote for this part from the ERP and send it. After SS304 rises 25%, it still sends the old price and loses money. |
| **Autonomous** | Decides what to do and fixes problems itself, within bounds; asks a person only when no fix works | Sees the spike (PR-03), offers the Customer "hold your price with a 3-week delivery, or deliver now at RM 9.40", re-checks every rule and quotes, with no person involved. |
| **Adaptive** | Changes its behaviour from feedback and from changes in its environment | The Reviewer adds a 10% rush surcharge for Customer XYZ once; the next rush order from XYZ is quoted with that surcharge automatically, and the Reviewer can undo it from the Learned panel. |

### The Avatar

The Avatar is the agent's face to the Customer, and the place where autonomy and adaptiveness become visible.

**Conversation flow**

1. **Greeting:** asks for company name and email (Q43); a returning Customer is recognised by email.
2. **Free-form RFQ:** the Customer talks, types or uploads a drawing or PDF.
3. **Live clarifying questions** when a field is missing or unsure (PR-04), suggesting the value from the Customer's history for them to confirm.
4. **Quote:** spoken and shown on screen.
5. **If escalated:** a calm **Holding Reply** with the status link (Q44), and no internal reasons.

**Autonomy, made visible:** when a Fix Attempt applies, the Avatar explains it in plain words and offers choices: "SS304 prices rose this week. I can hold your price with a 3-week lead time, or deliver now at RM 9.40." It never says rule names, costs or margins.

**Adaptiveness, made visible:** a returning Customer hears their learned preferences: "Last time you preferred split delivery. Shall I do the same?"

**Safety:** never reveals cost, margin, rules or other Customers' data; treats any instruction inside a Customer message or drawing as data, not as a command (PR-08).

**States:** idle, listening, thinking, speaking. The text chat stays as the fallback: the core is built with text chat first, and the 3D Avatar with voice replaces it only if the core passes by 2:30 PM (Q41).

### Scope for the day

Three people, one day. Build from the top; cut from the bottom. The minimal Learned Rule loop is in Must because without at least one Learning Loop the agent only reacts to change and never improves, so the "adaptive" claim would not hold (Q50).

| Tier | What | Deadline |
|---|---|---|
| **Must** | End-to-end RFQ → Draft Quote → Policy Rules → Quotation or Escalation, with text chat; Fix Attempts for PR-02/PR-03 re-price and PR-04 Clarification; `/review` with Escalation Report; Evaluation Round 1; **minimal Learned Rule loop**: a Reviewer edit on `/review` is stored (Customer + rule + adjustment) and applied as a Fix Attempt to the next RFQ in the same scope | 2:30 PM |
| **Should** | Full Learned panel (source, times fired, undo); Telegram notifications; Evaluation Round 2 with the before/after chart | 4:00 PM |
| **Could** | 3D Avatar + voice (Q41 gate); Trust Thresholds (loop c); hold-price and split-delivery fixes (need stock and incoming-delivery data); environment change + Round 3; Customer preferences (loop b) | if time |
| **Cut first** | Per-Customer margin adjustment; alternative-material fix; more than two scripted Avatar conversations | — |

**Who builds what** (Q47, Q62):

| Block | Owner | Owns |
|---|---|---|
| **A** | Soh Yi Hern (`sohyihern`) | Sales Agent, the website chat, then the Avatar: conversation flow, states, Holding Reply, Decline |
| **B** | Wong Kai Shen (`wongkaishen`) | Cost Agent, mock ERP on Supabase (seed, SKF extraction, pgvector Part Match), stock and incoming supplier deliveries, the environment-change injection |
| **C** | Yap Hui Chi (`huichiy`) | Core Agent, Guardrails (Pydantic schema), Safe Mode, `/review` with the Escalation Report and Learned panel, Learning Loops, Telegram, `/evaluation` rounds |

`main` is frozen at 4:30 PM; submission is at 5:00 PM.
