---
status: accepted (Q63, after Q56–Q58)
---

# How the agent learns

The agent adapts by recording outcomes and updating plain data (Learned Rules, Trust Thresholds, Customer preferences) with fixed calculations, never by training or fine-tuning a model and never by letting the LLM rewrite its own rules. This fits [ADR 0005](0005-core-agent-judges-code-guards.md): Guardrail *logic* stays fixed code, only bounded *parameters* (thresholds, scope overrides, learned fixes) move, and the Core Agent's judgement is never trained or rewritten by itself. Every learned item shows its source, scope and an undo on the Learned panel, so a Reviewer can see and reverse anything the agent learned.

## The three Learning Loops

| Loop | Learns from | Changes | Bounds | Today |
|---|---|---|---|---|
| **a. Learned Rules** | A Reviewer **edits** an Escalation, e.g. adds a 10% rush surcharge for Customer XYZ | Adds that edit as a Fix Attempt for the same scope (Customer + Policy Rule + part family), active after one edit, stored as an adjustment (e.g. +10%), never as a frozen price (Q58) | Price fixes stay inside the cap (Q51); never touches Safety Rules | Must (store + apply); Learned panel UI: Should |
| **b. Customer outcomes** | Which option a Customer picks, and whether they accept the Quotation | Orders the Avatar's options by the Customer's past picks ("Last time you preferred split delivery"); optionally nudges that Customer's margin | Margin only within 20–30%, default 25% | Preferences: Could. Margin: cut first (Q56) |
| **c. Trust Thresholds** | A Reviewer **approves unchanged** the same kind of Escalation for the same scope | After N unchanged approvals (N = 3 proposed) the relaxable rule stops escalating for that scope; one rejection or edit tightens it again | Only PR-02 and PR-07 (Q57); hard floor, e.g. margin never below 10%; Safety Rules never relax | Could |

Loop a learns *what the Reviewer changes*; loop c learns *where the Reviewer agrees*. They never overlap on one Escalation: an edit feeds a, an unchanged approval feeds c, a rejection tightens c.

## Every learned item records

- **Scope:** which Customer, Policy Rule and part family it applies to.
- **Source:** the Escalation and Reviewer decision(s) it came from (links to ER-7 Decision log).
- **Confidence:** how many decisions support it, and how often it has fired since.
- **Undo:** one click on the Learned panel removes it; the next RFQ behaves as before.

## The Learned panel on /review

One row per Learned Rule and Trust Threshold: what it does in plain words, scope, source decisions, times fired, created date, undo. This is the Reviewer's view of everything the agent has learned.

## Relation to ADR 0003

ADR 0003 sets the standard margin at 25%. Loop b's margin nudge would make that a per-Customer default within 20–30%. Decided (Q56): the margin nudge is cut today, so ADR 0003 stands unchanged. If it is ever added, ADR 0003 must be amended to say so.

## Considered options

- **Fine-tuning a model on Reviewer decisions:** not possible in a day, and the result cannot be inspected or undone per decision.
- **Letting the LLM keep free-text notes as memory:** cannot be bounded, audited or undone item by item.
