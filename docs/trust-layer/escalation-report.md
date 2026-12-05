# Escalation Report

What the **Reviewer** sees when an RFQ becomes an **Escalation**. Every number on the report links back to the ERP row it came from, so the Reviewer can check it without opening the ERP.

Because Escalation is the last resort, the report also shows what the agent already tried (ER-8). Each section has a stable ID so designs, tickets and feedback can point to it. Visual design is open; the content below is fixed.

## Summary

| ID | Section | Shows | Source |
|---|---|---|---|
| ER-1 | Failed rules | Each failed Policy Rule in red, with a one-line reason | Policy Check result ([policy-rules.md](policy-rules.md)) |
| ER-2 | Cost breakdown | Material, processing and margin; each figure clickable to its ERP row | Cost Agent output |
| ER-3 | Chart | Material price trend, or this part's past quoted prices | ERP material price history, past quotes |
| ER-4 | Reviewer actions | Approve as-is / Edit price / Reject | Reviewer input |
| ER-5 | RFQ vs extraction | Original RFQ (photo, PDF or text) beside the extracted fields and each field's confidence | Raw RFQ, Sales Agent output |
| ER-6 | Suggested fix | The agent's proposal, e.g. "RM 7.80/pc restores 15% margin"; one click to adopt | Cost Agent output |
| ER-7 | Decision log | Which action the Reviewer took, any price change, and their note | Audit log |
| ER-8 | Fix attempts tried | Each Fix Attempt the agent tried, the options offered to the Customer, and why each failed or was declined | Core Agent and Cost Agent output |

## Sections in detail

### ER-1 Failed rules

- Lists every failed rule by ID and name, e.g. `PR-03 Price spike: SS304 +25% vs 90-day average`.
- Rules that passed are shown collapsed, so the Reviewer can confirm they were checked.

### ER-2 Cost breakdown

- One line per cost component, with quantity, unit cost and subtotal.
- Clicking a figure opens the ERP row (table and record ID) it came from.

### ER-3 Chart

- Picks the chart that explains the failed rule: price trend for PR-03, past quoted prices for PR-07, otherwise past quoted prices if any exist.

### ER-4 Reviewer actions

- **Approve as-is:** the Draft Quote becomes the Quotation and appears on the Customer's RFQ status link.
- **Edit price:** the Reviewer changes the price; the edited Draft Quote becomes the Quotation.
- **Reject:** no Quotation is issued; the status link shows the RFQ was declined, and the Reviewer's note is kept internally.

### ER-5 RFQ vs extraction

- Left: the RFQ as received. Right: material, thickness, quantity, deadline and other fields, each with its confidence.
- Fields below the PR-04 threshold are highlighted.

### ER-6 Suggested fix

- Present only when the agent can propose a concrete change that would pass the failed rule.
- Adopting it fills the Edit price form; the Reviewer still confirms.

### ER-7 Decision log

- Records who decided, when, which action, the before and after price, and the note.
- Written to the audit log so the Quotation can be traced to the decision.

### ER-8 Fix attempts tried

- Escalation is a last resort, so the Reviewer sees what the agent already tried: e.g. "Re-price to RM 9.77 (+15% cap): margin 13%, still below 15%" or "Offered split delivery: Customer declined".
- Lets the Reviewer start from the agent's work instead of redoing it.

## Learned panel

Next to the Escalation list, `/review` has a **Learned panel**: one row per Learned Rule and Trust Threshold, with what it does in plain words, its scope, the decisions it came from, how often it has fired, and an undo ([ADR 0004](../adr/0004-how-the-agent-learns.md)).

## Change log

| Date | Change |
|---|---|
| 2026-12-05 | First version: ER-1 to ER-7. |
| 2026-12-05 | ER-8 Fix attempts tried and the Learned panel (Q59). |
