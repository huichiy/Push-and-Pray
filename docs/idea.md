# Idea: Trustworthy Autonomous Quotation Agent

## 1. Stakeholder

Admin and sales staff at Malaysian SME manufacturers (job shops, metal fabrication, packaging) who handle customer requests for quotation, often one person covering several companies, using legacy ERP systems such as AutoCount.

## 2. Challenge

Quoting is slow, manual and error-prone. Each request arrives in a different format (email, PDF, WhatsApp photo of a drawing), and staff must dig through a clunky ERP for past quotes, material costs and margins before replying. Existing AI tools can answer questions, but they can't be trusted to run this process on their own: they fail silently on missing data, ignore changes such as a material price spike, and give no signal about when a human should step in. So the work stays manual and customers wait days.

## 3. Result

Most routine requests get an accurate draft quotation within minutes with no human involvement, while unusual or risky ones are reliably escalated with a clear reason. Staff move from doing every quote by hand to reviewing only the exceptions, and every number the agent produces can be traced back to its source data.

## 4. Approach

We will build an autonomous quotation agent on OpenAI models, using Codex throughout the build. Humans are on the loop, not in it: the agent quotes routine RFQs on its own, staff watch what it does, and they step in only on Escalations. Terms are defined in [GLOSSARY.md](../GLOSSARY.md).

- **Customer channel:** a website where the Customer talks or types to a 3D avatar (the Sales Agent) and uploads drawings or PDFs. The avatar asks for company name and email, asks one Clarification question live if a field is missing, and gives the Quotation in the conversation, or a status link if the RFQ is escalated.
- **Intake (Sales Agent):** multimodal extraction of specs, quantities and deadlines from messy RFQs (text, PDFs, drawing photos), with a confidence per field. Off-topic messages get a reply, not a quote.
- **Tools (Cost Agent):** read-only access to a mock ERP on Supabase (synthetic data modelled on a real SME metal fabricator: sheet metal and conveyor parts, bought-out items such as SKF bearings) for past quotes, BOM and material costs. Vector search matches the Customer's description to an ERP part; every price is then read from that part by SQL. Repeat orders reuse the Reference Quote price and recalculate margin on today's costs ([ADR 0003](adr/0003-reuse-reference-quote-price.md)).
- **Trust layer (core focus):** eight fixed Policy Rules decide auto-proceed vs. escalate ([policy-rules.md](trust-layer/policy-rules.md), [ADR 0002](adr/0002-deterministic-policy-rules.md)), and a full audit trail links every figure to its data rows.
- **Adaptation:** detects changed conditions (material and bought-out price spikes, unfamiliar customer formats, missing ERP records, instructions hidden in an RFQ) and asks, adjusts or escalates instead of guessing.
- **Staff side:** a Telegram group notified of every Quotation sent and every Escalation; Reviewers decide Escalations on a review page with an Escalation Report ([escalation-report.md](trust-layer/escalation-report.md), [ADR 0001](adr/0001-escalation-only-review.md)).
- **Evaluation:** an Evaluation Set of about 20 routine and adversarial RFQs, run live from an evaluation page and scored on whether each decision is right.
- **Scope for the day:** one end-to-end flow from RFQ to Quotation or Escalation with the evaluation results shown live, first with a text chat box; the 3D avatar and voice replace it only if the core passes by 2:30 PM.
