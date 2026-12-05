# The Core Agent judges quality; code guards money and safety

Supersedes [ADR 0002](0002-deterministic-policy-rules.md), keeping its core idea: the final decision on money is never left to an LLM alone.

A **Core Agent** orchestrates the Sales Agent and Cost Agent (the "agents as tools" pattern), reviews their work, and sends it back with feedback for one round of reflection. It also decides the four Policy Rules that need judgement: PR-01 Unknown part, PR-04 Missing or unsure field, PR-07 Inconsistent with history, PR-08 Suspicious instruction. The four rules that are arithmetic stay as code **Guardrails** and are the last gate before anything is sent: PR-02 Low margin, PR-03 Price spike, PR-05 Rush deadline, PR-06 High value. We chose this split because an LLM is good at judgement (does this extraction match the drawing? does this explanation hold?) and bad at repeatable arithmetic; because the Core Agent reads the same RFQ as the agents it reviews and can be misled by the same hidden instruction; and because a judge on the same model shares its blind spots. Fewer fixed rules does not by itself make the agent adaptive; the Learning Loops do ([ADR 0004](0004-how-the-agent-learns.md)).

## Code fallback for the judgement rules

Each judgement rule also has a fixed code version. When the Core Agent cannot answer (the model is unreachable or rate-limited with HTTP 429 after retries), the system runs in **Safe Mode** and uses the code versions instead, so no RFQ is ever decided by nobody. Safe Mode is deliberately more cautious than normal mode: when in doubt it escalates or parks, never declines or relaxes. Details: [policy-rules.md](../trust-layer/policy-rules.md#safe-mode) (Q66).

## Guardrails are data-driven

Each Guardrail is defined in a Pydantic schema (metric, inputs, operator, threshold, hard floor, scope overrides) whose inputs are filled from the numbers on the Draft Quote and the cost breakdown. Thresholds and per-scope Trust Threshold overrides change as data; the formulas themselves are named functions in code, never strings evaluated at run time, because Learned Rules write into this schema and a stored formula string would let whoever writes it run code on the server (Q67).

## Consequences

- About 5–7 model calls per RFQ instead of about 2, so the Avatar's "thinking" state lasts longer.
- Judgement outcomes vary between runs, so Evaluation numbers come from replay mode (Q61).
- Q19 ("no extra agents") is replaced: there are now three agents.
