# Idea: Trustworthy Autonomous Quotation Agent

## 1. Stakeholder

Admin and sales staff at Malaysian SME manufacturers (job shops, metal fabrication, packaging) who handle customer requests for quotation, often one person covering several companies, using legacy ERP systems such as AutoCount.

## 2. Challenge

Quoting is slow, manual and error-prone. Each request arrives in a different format (email, PDF, WhatsApp photo of a drawing), and staff must dig through a clunky ERP for past quotes, material costs and margins before replying. Existing AI tools can answer questions, but they can't be trusted to run this process on their own: they fail silently on missing data, ignore changes such as a material price spike, and give no signal about when a human should step in. So the work stays manual and customers wait days.

## 3. Result

Most routine requests get an accurate draft quotation within minutes with no human involvement, while unusual or risky ones are reliably escalated with a clear reason. Staff move from doing every quote by hand to reviewing only the exceptions, and every number the agent produces can be traced back to its source data.

## 4. Approach

We will build an autonomous quotation agent on OpenAI models, using Codex throughout the build.

- **Intake:** multimodal extraction of specs, quantities and deadlines from messy RFQs (PDFs, images, emails).
- **Tools:** read-only access to a mock ERP database (synthetic data modelled on a real SME setup) for past quotes, BOM and material costs, plus a costing calculator.
- **Trust layer (core focus):** confidence scoring per field, policy rules for auto-proceed vs. escalate (unknown part, margin below threshold, cost change vs. history), and a full audit trail linking every figure to its data rows.
- **Adaptation:** detects changed conditions (new material prices, unfamiliar customer formats, missing ERP records) and adjusts or escalates instead of guessing.
- **Evaluation:** a test set of normal and adversarial RFQs to show reliability, demoed through a simple review dashboard.
- **Scope for the day:** one end-to-end flow from RFQ to draft quote or escalation, with the evaluation results shown live.
