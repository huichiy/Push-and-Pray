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
A fixed, checkable condition that a **Draft Quote** must pass to proceed without a **Reviewer**.
_Avoid_: guardrail, heuristic, check

**Routine RFQ**:
An **RFQ** whose **Draft Quote** passes every **Policy Rule**, so no person looks at it.
_Avoid_: normal request, happy path

**Escalation**:
Handing an **RFQ** to the **Reviewer** because at least one **Policy Rule** failed, together with the rule and the reason.
_Avoid_: exception, flag, alert

**Escalation Report**:
What the **Reviewer** sees for an **Escalation**: the failed **Policy Rules**, the evidence behind each figure, and the actions they can take.
_Avoid_: dashboard, alert page

**Sales Agent**:
The agent that faces the **Customer**: it reads the **RFQ** into fields with a confidence for each, and writes the **Quotation** reply.
_Avoid_: intake bot, chatbot

**Cost Agent**:
The agent that faces the ERP: it matches parts, reads costs and builds the **Draft Quote**, citing the ERP record behind every figure.
_Avoid_: pricing bot, calculator

**Evaluation Set**:
A fixed collection of **RFQs**, routine and adversarial, each labelled with the expected outcome: **Quotation**, **Escalation** with which **Policy Rules**, **Clarification**, or **Off-topic Message**. Scored on whether the decision is right, not on exact prices.
_Avoid_: test cases, benchmark

**Reviewer**:
The person at the manufacturer who decides on an **Escalation**: a sales or admin staff member, or the owner.
_Avoid_: boss, approver, admin
