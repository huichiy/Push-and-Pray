import os
from datetime import UTC, datetime, time
from pathlib import Path
from typing import Annotated, Literal

from agents import Model
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from app.contracts import Escalation, Quotation, RFQRequest
from app.core_agent import CoreAgentError, resolve_price_fix, run_core_agent
from app.price_fixes import PriceFixProposal
from app.erp_cost_agent import ERPCostAgent
from app.fixtures import fixture_guardrail_draft_quotes
from app.guardrails import check_guardrails
from app.parked import ParkRFQ, save_parked
from app.sales_agent import SalesAgent, SalesExtraction, SalesExtractionError
from app.sales_agent_adapter import RealSalesAgent
from app.stub_agents import StubCostAgent, StubSalesAgent
from app.review_api import get_review_store, router as review_router

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

app = FastAPI(title="Push-and-Pray")
app.include_router(review_router)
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


class HoldingReply(BaseModel):
    rfq_id: str
    status: Literal["escalated", "parked"] = "escalated"
    message: str = "We received your request. Our team will review it and get back to you."
    status_path: str


class PriceChoice(BaseModel):
    rfq_id: str
    status: Literal["price_choice"] = "price_choice"
    message: str = "We can offer the following revised price. Would you like to accept it or ask our team to review your request?"
    proposed_quotation: Quotation
    decision_path: str


class PriceChoiceDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["accept", "decline"]


received_escalations: list[Escalation] = []


def get_core_model() -> Model | None:
    """Use the configured model unless the caller injects a test model."""
    return None


@app.post("/rfq", response_model=Quotation | PriceChoice, responses={202: {"model": HoldingReply}})
async def submit_rfq(
    request: RFQRequest, model: Annotated[Model | None, Depends(get_core_model)]
) -> Quotation | PriceChoice | JSONResponse:
    use_sales_agent = os.getenv("OPENAI_API_KEY", "").strip() or os.getenv("SIMULATE_MODEL_429") in ("core", "all")
    sales_agent = RealSalesAgent() if use_sales_agent else StubSalesAgent()
    cost_agent = ERPCostAgent() if os.getenv("ERP_DATABASE_URL") else StubCostAgent()
    try:
        result = await run_core_agent(
            request, sales_agent=sales_agent, cost_agent=cost_agent, model=model
        )
    except ParkRFQ as park:
        with get_review_store().connect() as db:
            token = save_parked(db, park, request)
        reply = HoldingReply(
            rfq_id=park.rfq_id, status="parked", status_path=f"/status/{token}",
            message="We received and saved your request. We'll continue as soon as our system is available.",
        )
        return JSONResponse(reply.model_dump(), status_code=202)
    except CoreAgentError as exc:
        raise HTTPException(503, "We couldn't complete your RFQ review. Please try again.") from exc
    if isinstance(result.decision, PriceFixProposal):
        token = get_review_store().register_price_choice(result.decision)
        return PriceChoice(rfq_id=result.decision.candidate.rfq_id,
                           proposed_quotation=Quotation.from_draft_quote(result.decision.candidate),
                           decision_path=f"/rfq/price-choices/{token}")
    if isinstance(result.decision, Escalation):
        received_escalations.append(result.decision)
        token = get_review_store().register(result.decision)
        reply = HoldingReply(rfq_id=result.decision.rfq_id, status_path=f"/status/{token}")
        return JSONResponse(reply.model_dump(), status_code=202)
    return result.decision


@app.post("/rfq/price-choices/{token}", response_model=Quotation, responses={202: {"model": HoldingReply}})
async def choose_price(token: str, request: PriceChoiceDecision,
                       model: Annotated[Model | None, Depends(get_core_model)]) -> Quotation | JSONResponse:
    store = get_review_store()
    try:
        proposal = store.price_choice(token)
        decision = await resolve_price_fix(proposal, accept=request.action == "accept", model=model)
        status_token = store.finish_price_choice(token, decision)
    except KeyError:
        raise HTTPException(404, "Price choice not found") from None
    except FileExistsError as exc:
        raise HTTPException(409, str(exc)) from None
    except CoreAgentError as exc:
        raise HTTPException(503, "We couldn't review the revised price. Please try again.") from exc
    if isinstance(decision, Escalation):
        reply = HoldingReply(rfq_id=decision.rfq_id, status_path=f"/status/{status_token}")
        return JSONResponse(reply.model_dump(), status_code=202)
    return decision


@app.get("/escalations")
def list_escalations() -> list[Escalation]:
    """Return the fixture Escalations followed by RFQs awaiting review."""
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
    store = get_review_store()
    for escalation in escalations + received_escalations:
        store.register(escalation)
    return store.all()
