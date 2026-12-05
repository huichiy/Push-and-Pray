# Push-and-Pray

A Quotation Agent for Malaysian metal fabricators that turns Customer RFQs into Draft Quotes for automated checks and review.

## Run locally

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), Node.js 22 or newer, and [pnpm](https://pnpm.io/installation). uv uses Python 3.13 for the backend.

- **Backend** at `http://localhost:8000`. From `backend/`, run `uv run uvicorn app.main:app --reload`.
- **Frontend** at `http://localhost:3000`. Run `pnpm install` once in `frontend/`, then run `pnpm dev` there.

The chat shows the Sales Agent's extracted fields and confidence scores and can ask a Clarification. With the Core Agent configured, it also returns a Quotation, an optional revised-price choice, or a Holding Reply with a status link.

## Local settings

For Supabase and OpenAI integration, copy `backend/.env.example` to `backend/.env`, then fill in `SUPABASE_URL`, `SUPABASE_KEY`, and `OPENAI_API_KEY` as needed. The backend loads this file on startup.

Set `NEXT_PUBLIC_BACKEND_URL` in `frontend/.env.local` to use a different backend URL. It defaults to `http://localhost:8000`.

## Checks

- In `backend/`, run `uv run pytest`.
- In `frontend/`, run `pnpm build`.

The shared Pydantic contracts are in `backend/app/contracts.py`. The Guardrail schema, default thresholds, and runner are in `backend/app/guardrails.py`. Tests can import the synthetic Draft Quotes from `app.fixtures`.

## Text RFQ extraction (issue #4)

The Sales Agent extracts part description, material, thickness, quantity, and requested delivery date. Missing or ambiguous fields show as unconfirmed. The chat uses the conversation API. `POST /rfq/extract` remains available for extraction alone.

Set `OPENAI_API_KEY` for model-based extraction. You can set `SALES_AGENT_MODEL` to another model that supports Structured Outputs. Without a key, the local demo reads explicit specifications for a single familiar part. Try “Please quote 100 SS304 mounting brackets, 2 mm thick, by 19 December 2026.”

## RFQ conversation (issue #9)

Omit a required field to try a Clarification. Save the status link and leave the page to park the RFQ. Open the link to answer the same question. The chat suggests previously captured values for the same part only when the browser and Customer email both match. Fields below 75% confidence are treated as unconfirmed for the Clarification.

Conversations persist in `backend/.conversation/rfqs.sqlite3` by default. Set `CONVERSATION_DB_PATH` to a persistent, writable location when deploying. An incomplete Clarification or an Escalation from the Core Agent opens the same Reviewer workflow and returns a Customer status link. The bearer-protected `GET /conversation/review/escalations` also serves Escalations captured by the conversation API when `REVIEWER_ACCESS_TOKEN` is configured.

## Drawing photo and PDF RFQs (issue #13)

Attach one JPEG, PNG, WebP, or PDF up to 10 MB in the chat. The RFQ note is optional and can supply details such as quantity or delivery date. The Sales Agent reads the same five fields as a text RFQ. An unreadable field triggers a Clarification while the other readable details are kept.

Attachment extraction requires `OPENAI_API_KEY` and defaults to `gpt-5.4-mini`. If you set `SALES_AGENT_MODEL`, choose a model that supports image and PDF input with Structured Outputs. The conversation database keeps the filename, optional note, and extracted fields. The uploaded file is used during extraction.

## Mock ERP and Cost Agent (task #5)

The internal entry point is `app.cost_agent.cost_rfq(CostRequest) -> DraftQuote`.
The Core Agent supplies extracted fields and then checks the returned Draft Quote.
The Core Agent reviews the Draft Quote before it becomes a Quotation.

Use a dedicated PostgreSQL database with pgvector available. For a disposable local database:

```powershell
docker run --detach --rm --name push-pray-erp -e POSTGRES_PASSWORD=local-demo-only -p 127.0.0.1:5433:5432 pgvector/pgvector:pg16
```

In `backend/.env`, set `ERP_ADMIN_DATABASE_URL=postgresql://postgres:local-demo-only@localhost:5433/postgres`.
From `backend/`, run `uv run python -m app.seed_erp --as-of 2026-12-05`.
This creates the schema and `erp_reader` role, then seeds 10 Customers, 30 sheet-metal/conveyor parts with BOMs and lead times,
6 cost components (including fasteners and a SKF bearing), 90 preceding days of prices plus current prices, and 100 past quotes.
Rerunning with the same date inserts missing records without resetting existing scenario changes.
Use a fresh database for a different seed date. All prices are synthetic; no catalogue PDF is included.

Set the reader password through your database administrator. For the disposable container above:

```powershell
docker exec push-pray-erp psql -U postgres -c "ALTER ROLE erp_reader PASSWORD 'local-reader-only';"
```

Set `ERP_DATABASE_URL=postgresql://erp_reader:local-reader-only@localhost:5433/postgres` in `backend/.env`,
then run `uv run python -m app.demo_cost`. The internal demo returns 100 L-brackets at RM 8.50 each,
RM 650 current cost and RM 850 total price, with ERP evidence. Keep the admin URL only in the local seed environment;
the application runtime only needs the reader URL. Never expose the internal Draft Quote output to Customers.

Part Match uses pgvector cosine distance over deterministic 256-dimensional token vectors for this mock catalogue.
These are lexical demo vectors, not semantic model embeddings. Changing the encoder requires re-embedding every part;
PR-01 similarity thresholds still need Evaluation Set tuning. Supplied material/thickness constrain candidate parts.
Only the matched ID is used to retrieve SQL costs. No prices come from RFQ text or vectors.

Reference Quotes use the most recent earlier quote for the same Customer and part at an inclusive 0.5x–2x quantity.
Otherwise the unit price is current cost divided by 0.75 (25% gross margin), rounded half-up to cents.
Current BOM prices are selected as of the RFQ date; the 90-day average excludes that date.
The seed holds SS304 and SKF flat and raises aluminium 5052 by 15% on the seed date.
Missing matches, quantities, BOMs or current prices leave totals unset; connection errors propagate to the Core Agent.

Database tests are opt-in because they create a schema, role and seed records. Point `TEST_ERP_ADMIN_URL` at an empty,
disposable pgvector database and run `uv run pytest`. Without it, the three integration tests are skipped.
The tests verify SQL pricing, Customer isolation, seed idempotence, and write rejection even when transaction read-only mode is disabled.

## Customer price Fix Attempts (issue #8)

When PR-02 or PR-03 fails without another blocking rule, the chat offers a revised price
with Accept and Decline controls. Each unit price moves toward 25% margin,
capped at 115% of its Reference Quote price (or first Draft Quote price), rounded down
to cents at the cap. A fix that cannot restore 15% margin escalates with its attempted fix.

Offers persist in the review SQLite database behind unguessable, single-use choice tokens.
Accept re-runs all four Core Agent Judgement Rules on the saved candidate and then all four
code Guardrails; it does not start another extraction or fix round. PR-03 retains the actual
spike evidence and recognizes only a verified capped re-price on current costs as resolved.
For PR-07, percentage price change must match recorded percentage unit-cost change within
two percentage points; missing historical cost evidence requires review. Decline records
the Customer's reason in the Escalation and returns its status link. Model failures leave
the offer unanswered so the Customer can retry. Duplicate decisions return HTTP 409.

For a returning Customer (#22), the chat matches their email without regard to case and
offers their last choice first: accepting the revised price or asking for team review.
The Customer confirms a choice for each RFQ. Preferences affect the order of the options only.

Run `python -m pytest tests/test_price_fixes.py` in the backend environment for the scripted
repeat-bracket demo, cap checks, acceptance/decline flow, and safety regression checks.
These use recorded synthetic costs and scripted model judgements, without live API calls.

## Escalation Report and Reviewer decisions (issue #10)

This work builds on Core Agent PR #26. `/review` opens each Escalation's ER-1–ER-8 report,
including cost evidence, price history, extraction confidence, suggested price fixes, and the decision log.
Click a cost or chart value to inspect its cited ERP record. Material price history is fetched in one
read-only query per line item; synthetic fixtures explicitly report when dated history is unavailable.

Approve as-is issues the existing Draft Quote. Edit price accepts one RM unit price per line and recalculates
line totals and the Quotation total using Decimal arithmetic. Reject issues no Quotation.
Each decision records the entered Reviewer name, time, action, before/after total, edited unit prices, and internal note.
Decisions are final for this flow; repeated or simultaneous submissions return HTTP 409.

Escalations, decisions, and unguessable Customer status links persist in `backend/reviews.sqlite3`
(override with `REVIEW_DATABASE_PATH`). The file is ignored by Git. The Holding Reply links to
`/status/<token>`, which shows pending, the approved Quotation, or a polite Decline; it never returns
costs, Policy Rules, or Reviewer notes. Refresh the status page after a decision.

This remains a local demo: staff routes have no authentication and Reviewer names are self-reported.
Use a private staff deployment/authentication layer before exposing `/escalations` publicly.
The report shows each confidence score and highlights missing values. The chat uses its own
Clarification threshold before submitting a complete RFQ to the Core Agent.
