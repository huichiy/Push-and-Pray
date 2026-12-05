# Push-and-Pray

A Quotation Agent for Malaysian metal fabricators that turns Customer RFQs into Draft Quotes for automated checks and review.

## Run locally

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), Node.js 22 or newer, and [pnpm](https://pnpm.io/installation). uv uses Python 3.13 for the backend.

- **Backend** at `http://localhost:8000`. From `backend/`, run `uv run uvicorn app.main:app --reload`.
- **Frontend** at `http://localhost:3000`. Run `pnpm install` once in `frontend/`, then run `pnpm dev` there.

The chat returns a Demo Quotation priced from a synthetic Draft Quote. `/review` lists fixture Escalations from the four Guardrails. `/evaluation` is a placeholder.

## Local settings

For Supabase and OpenAI integration, copy `backend/.env.example` to `backend/.env`, then fill in `SUPABASE_URL`, `SUPABASE_KEY`, and `OPENAI_API_KEY`. The backend loads this file on startup. The demo runs with no credentials.

Set `NEXT_PUBLIC_BACKEND_URL` in `frontend/.env.local` to use a different backend URL. It defaults to `http://localhost:8000`.

## Checks

- In `backend/`, run `uv run pytest`.
- In `frontend/`, run `pnpm build`.

The shared Pydantic contracts are in `backend/app/contracts.py`. The Guardrail schema, default thresholds, and runner are in `backend/app/guardrails.py`. Tests can import the synthetic Draft Quotes from `app.fixtures`.
