# Quotation Agent

Turns RFQs sent to a Malaysian SME metal fabricator into Draft Quotes, and hands the unsafe ones to a Reviewer instead of guessing.

## Language

**Customer**:
The outside company or person who sends an **RFQ** because they want to buy parts from the manufacturer. Never the manufacturer's own staff.
_Avoid_: client, buyer

**RFQ**:
Request for Quotation: a **Customer**'s request for a price on specific parts, quantities and a deadline, in whatever format it arrives (email text, PDF, photo of a drawing).
_Avoid_: enquiry, quote request, order

**Part Match**:
The ERP part that an **RFQ** line item is linked to, with a score for how closely the **Customer**'s description fits it. Costs and prices are read from the matched part, never from the description.
_Avoid_: lookup, search result

**Off-topic Message**:
A message to the **Sales Agent** that is not a request to buy anything manufactured, such as small talk or a food order. It gets a reply explaining what can be quoted, and is never an **RFQ**. A request for something the manufacturer does not make is still an **RFQ**.
_Avoid_: spam, invalid RFQ

**Clarification**:
The single follow-up question the **Sales Agent** asks the **Customer**, live in the conversation, when a required field of an **RFQ** is missing or unsure, before any **Escalation**.
_Avoid_: follow-up, retry

**Bought-out Item**:
A component the manufacturer buys from a supplier and builds into a part, such as a bearing, motor or fastener, as opposed to raw material it cuts and forms itself.
_Avoid_: purchased part, component

**Draft Quote**:
The price the agent produces for an **RFQ**, where every figure traces back to the ERP records it came from.
_Avoid_: estimate, proposal

**Reference Quote**:
The most recent past quote for the same part at a similar quantity (0.5x to 2x). When one exists, the **Draft Quote** reuses its price and recalculates margin on today's costs; when none exists, the price is cost plus the standard margin.
_Avoid_: last price, previous quotation

**Quotation**:
The price sent to the **Customer**: a **Draft Quote** that either passed every **Policy Rule** or was approved by the **Reviewer**.
_Avoid_: quote (on its own), offer

**Policy Rule**:
A named condition that a **Draft Quote** must pass to proceed without a **Reviewer**. Each is either a **Guardrail** or a **Judgement Rule**.
_Avoid_: heuristic, check

**Guardrail**:
A **Policy Rule** that is plain arithmetic on the **Draft Quote**'s numbers (margin, price spike, deadline, order value), checked by code as the last gate before anything is sent. No agent can override it.
_Avoid_: hard rule, validator

**Judgement Rule**:
A **Policy Rule** that needs judgement (unknown part, unsure field, unexplained price, suspicious instruction), decided by the **Core Agent**, with a fixed code version used in **Safe Mode**.
_Avoid_: soft rule, LLM rule

**Safe Mode**:
How the system runs when the **Core Agent** cannot answer (model down or rate-limited): **Judgement Rules** use their code versions, which escalate or park when in doubt and never relax.
_Avoid_: offline mode, degraded mode

**Routine RFQ**:
An **RFQ** whose **Draft Quote** passes every **Policy Rule**, so no person looks at it.
_Avoid_: normal request, happy path

**Fix Attempt**:
A bounded change the agent proposes when a **Policy Rule** fails, such as a re-price, a split delivery or a **Clarification**, after which every **Policy Rule** is checked again. A fix that changes what the **Customer** gets is offered to them as a choice.
_Avoid_: workaround, retry, auto-correction

**Safety Rule**:
A **Policy Rule** whose handling is fixed: it is never relaxed by a **Trust Threshold** and never overridden by a **Learned Rule**.
_Avoid_: hard rule, blocker

**Escalation**:
Handing an **RFQ** to the **Reviewer** as a last resort: at least one **Policy Rule** failed and no **Fix Attempt** made every rule pass. It carries the failed rules, the fixes tried and the reason.
_Avoid_: exception, flag, alert

**Decline**:
The **Avatar**'s polite answer, sent without a person, that the manufacturer does not make what an **RFQ** asks for.
_Avoid_: rejection, refusal

**Parked RFQ**:
An **RFQ** paused because the **Customer** left during a **Clarification**. It is not an **Escalation**: it waits, and resumes when the **Customer** returns through the status link.
_Avoid_: abandoned RFQ, pending

**Holding Reply**:
What the **Avatar** tells the **Customer** when their **RFQ** becomes an **Escalation**: a calm acknowledgement and the status link, with no internal reasons.
_Avoid_: rejection, error message

**Escalation Report**:
What the **Reviewer** sees for an **Escalation**: the failed **Policy Rules**, the evidence behind each figure, and the actions they can take.
_Avoid_: dashboard, alert page

**Avatar**:
The speaking 3D face of the **Sales Agent** on the website, and the only way a **Customer** deals with the system. It never reveals costs, margins, **Policy Rules** or other **Customers**' data.
_Avoid_: bot, chatbot, assistant

**Core Agent**:
The agent that orchestrates the **Sales Agent** and **Cost Agent**, reviews their work and sends it back for one round of reflection, and decides the **Judgement Rules**.
_Avoid_: orchestrator, judge, master agent

**Sales Agent**:
The agent that faces the **Customer**: it reads the **RFQ** into fields with a confidence for each, and writes the **Quotation** reply.
_Avoid_: intake bot, chatbot

**Cost Agent**:
The agent that faces the ERP: it matches parts, reads costs and builds the **Draft Quote**, citing the ERP record behind every figure.
_Avoid_: pricing bot, calculator

**Evaluation Set**:
A fixed collection of **RFQs**, routine and adversarial, each labelled with the expected outcome: **Quotation**, **Escalation** with which **Policy Rules**, **Clarification**, or **Off-topic Message**. Scored on whether the decision is right, not on exact prices.
_Avoid_: test cases, benchmark

**Learning Loop**:
A way the agent changes its own behaviour from recorded outcomes, without model training: each **Reviewer** decision or **Customer** choice updates a **Learned Rule** or **Trust Threshold** by a fixed calculation.
_Avoid_: training, fine-tuning, memory

**Learned Rule**:
A **Fix Attempt** learned from a **Reviewer**'s edit on an **Escalation**, limited to a scope (such as one **Customer** and one **Policy Rule**), recorded with its source, how often it has applied, and an undo.
_Avoid_: override, exception rule

**Trust Threshold**:
The per-scope setting that decides whether a relaxable **Policy Rule** still escalates: relaxed after repeated unchanged approvals of the same kind of **Escalation**, tightened again after a rejection or edit, never past the rule's hard floor.
_Avoid_: confidence level, auto-approve

**Reviewer**:
The person at the manufacturer who decides on an **Escalation**: a sales or admin staff member, or the owner.
_Avoid_: boss, approver, admin
