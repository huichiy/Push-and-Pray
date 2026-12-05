---
status: superseded by ADR-0005
---

# Policy Rules are fixed code, not LLM judgement

Whether an RFQ proceeds or becomes an Escalation is decided by fixed, checkable Policy Rules ([list](../trust-layer/policy-rules.md)), not by asking a model. The LLM still does what it is good at, reading messy RFQs, giving per-field confidence and matching part names, and its outputs feed the rules. We chose this because the problem we solve is that AI tools give no reliable signal about when a human should step in: the same RFQ must always give the same decision, and every Escalation must name the rule that failed.
