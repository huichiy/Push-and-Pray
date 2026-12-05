from datetime import UTC, datetime, time
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.contracts import Customer, Escalation, Quotation, RFQRequest
from app.conversation_api import router as conversation_router
from app.fixtures import fixture_draft_quote, fixture_guardrail_draft_quotes
from app.guardrails import check_guardrails
from app.sales_agent import SalesAgent, SalesExtraction, SalesExtractionError

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

app = FastAPI(title="Push-and-Pray")
app.include_router(conversation_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/rfq/extract")
async def extract_rfq(request: RFQRequest) -> SalesExtraction:
    try:
        return await SalesAgent().extract(request)
    except SalesExtractionError as exc:
        raise HTTPException(503, "RFQ extraction is temporarily unavailable.") from exc


@app.post("/rfq")
def submit_rfq(request: RFQRequest) -> Quotation:
    """Return a clearly marked stand-in priced from a synthetic Draft Quote."""
    draft_quote = fixture_draft_quote().model_copy(
        update={
            "rfq_id": f"demo-{uuid4()}",
            "customer": Customer(name=request.customer_name, email=request.customer_email),
            "raw_rfq_text": request.message,
        }
    )
    return Quotation.from_draft_quote(draft_quote, is_demo=True)


@app.get("/escalations")
def list_escalations() -> list[Escalation]:
    """Build the fixture Escalations for the Reviewer demo."""
    escalations = []
    for draft_quote in fixture_guardrail_draft_quotes():
        results = check_guardrails(draft_quote)
        failed_rules = [result for result in results if not result.passed]
        if failed_rules:
            escalations.append(
                Escalation(
                    rfq_id=draft_quote.rfq_id,
                    draft_quote=draft_quote,
                    failed_rules=failed_rules,
                    passed_rules=[result for result in results if result.passed],
                    created_at=datetime.combine(draft_quote.rfq_date, time.min, tzinfo=UTC),
                )
            )
    return escalations
