"""Persist RFQ conversations and expose only Customer-safe state to the chat."""

import os
import re
import secrets
import sqlite3
from contextlib import closing, contextmanager
from datetime import date
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from agents import Model
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, StringConstraints, ValidationError
from starlette.concurrency import run_in_threadpool

from app.agent_ports import AgentUnavailableError
from app.contracts import Customer, Escalation, NonBlank, Quotation, RFQRequest
from app.conversation import (
    DECLINE, OFF_TOPIC, Conversation, ConversationReply, apply_answer, confirms_suggestions,
    customer_reply, looks_like_rfq, message_intent, missing_fields, unresolved_escalation,
)
from app.core_agent import CoreAgentError, run_core_agent
from app.erp_cost_agent import ERPCostAgent
from app.parked import ParkRFQ
from app.price_fixes import PriceFixProposal
from app.review_api import get_review_store
from app.rfq_responses import HoldingReply, PriceChoice, get_core_model
from app.rfq_upload import read_rfq_upload
from app.sales_agent import SalesAgent, SalesExtraction, SalesExtractionError
from app.sales_agent_adapter import RealSalesAgent
from app.stub_agents import StubCostAgent

router = APIRouter(prefix="/conversation")
DEFAULT_STORE = Path(__file__).resolve().parents[1] / ".conversation" / "rfqs.sqlite3"
CoreModel = Annotated[Model | None, Depends(get_core_model)]


class ConversationStart(RFQRequest):
    browser_key: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None


class ClarificationAnswer(BaseModel):
    message: NonBlank


@contextmanager
def _store():
    path = Path(os.getenv("CONVERSATION_DB_PATH") or DEFAULT_STORE)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as database, database:
        database.execute(
            """CREATE TABLE IF NOT EXISTS conversations (
                token TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                browser_key TEXT,
                email TEXT NOT NULL,
                payload TEXT NOT NULL
            )"""
        )
        yield database


def _insert(conversation: Conversation, browser_key: str | None) -> None:
    with _store() as database:
        database.execute(
            "INSERT INTO conversations VALUES (?, ?, ?, ?, ?)",
            (conversation.token, conversation.status, browser_key, conversation.customer.email.casefold(),
             conversation.model_dump_json()),
        )


def _get(token: str) -> Conversation:
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise HTTPException(404, "RFQ status link unavailable.")
    with _store() as database:
        row = database.execute("SELECT status, payload FROM conversations WHERE token = ?", (token,)).fetchone()
    if row is None:
        raise HTTPException(404, "RFQ status link unavailable.")
    status, payload = row
    conversation = Conversation.model_validate_json(payload)
    return conversation.model_copy(update={"status": status})


def _history(browser_key: str | None, email: str) -> list[SalesExtraction]:
    if browser_key is None:
        return []
    with _store() as database:
        rows = database.execute(
            """SELECT payload FROM conversations
               WHERE browser_key = ? AND email = ? AND status IN ('received', 'quoted')
               ORDER BY rowid DESC""",
            (browser_key, email.casefold()),
        ).fetchall()
    return [Conversation.model_validate_json(row[0]).extraction for row in rows]


def _finish(conversation: Conversation) -> Conversation:
    with _store() as database:
        database.execute(
            """UPDATE conversations SET status = ?, payload = ?
               WHERE token = ? AND status IN ('clarification', 'parked')""",
            (conversation.status, conversation.model_dump_json(), conversation.token),
        )
    return _get(conversation.token)


async def _extract(rfq: RFQRequest, feedback: str | None = None) -> SalesExtraction | None:
    try:
        return await RealSalesAgent().extract_live(rfq, feedback)
    except AgentUnavailableError:
        return None


async def _review_captured_rfq(conversation: Conversation, model: Model | None, message: str) -> None:
    simulating = os.getenv("SIMULATE_MODEL_429") in ("core", "all")
    if model is None and not os.getenv("OPENAI_API_KEY", "").strip() and not simulating:
        return
    rfq = RFQRequest(
        customer_name=conversation.customer.name, customer_email=conversation.customer.email, message=message,
    )
    cost_agent = ERPCostAgent() if os.getenv("ERP_DATABASE_URL") else StubCostAgent()
    try:
        result = await run_core_agent(
            rfq, sales_agent=RealSalesAgent(conversation.extraction, has_attachment=conversation.has_attachment),
            cost_agent=cost_agent, model=model, rfq_id=conversation.rfq_id, rfq_date=conversation.rfq_date,
            has_attachment=conversation.has_attachment,
        )
    except ParkRFQ:
        conversation.status = "parked"
        return
    except CoreAgentError as exc:
        raise HTTPException(503, "We couldn't complete your RFQ review. Please try again.") from exc
    if isinstance(result.decision, Escalation):
        conversation.status = "escalated"
        conversation.escalation = result.decision
    elif isinstance(result.decision, PriceFixProposal):
        conversation.status = "price_choice"
        conversation.price_proposal = result.decision
        conversation.price_choice_token = secrets.token_urlsafe(32)
    else:
        conversation.status = "quoted"
        conversation.quotation = result.decision


def _public_reply(conversation: Conversation) -> ConversationReply:
    """Publish only the outcome saved by this conversation's state transition."""
    decision: Escalation | Quotation | PriceChoice | HoldingReply | None = (
        conversation.escalation or conversation.quotation
    )
    if conversation.price_proposal is not None:
        store = get_review_store()
        token = store.register_price_choice(conversation.price_proposal, token=conversation.price_choice_token)
        decision = store.price_choice_result(token)
        if decision is None:
            decision = PriceChoice(
                rfq_id=conversation.rfq_id,
                proposed_quotation=Quotation.from_draft_quote(conversation.price_proposal.candidate),
                decision_path=f"/rfq/price-choices/{token}",
            )
    if isinstance(decision, Escalation):
        token = get_review_store().register(decision)
        decision = HoldingReply(rfq_id=decision.rfq_id, status_path=f"/status/{token}")
    return customer_reply(conversation, decision)


@router.post("", response_model=ConversationReply)
async def start_conversation(request: ConversationStart, model: CoreModel) -> ConversationReply:
    intent = message_intent(request.message)
    if intent == "off_topic":
        return ConversationReply(status=intent, message=OFF_TOPIC)
    if intent == "declined":
        return ConversationReply(status=intent, message=DECLINE)
    extraction = await _extract(request)
    if extraction is not None and not looks_like_rfq(request.message, extraction):
        return ConversationReply(status="off_topic", message=OFF_TOPIC)
    return await _capture_rfq(request, extraction, model)


@router.post("/attachment", response_model=ConversationReply)
async def start_attachment_conversation(request: Request, model: CoreModel) -> ConversationReply:
    upload = await read_rfq_upload(request)
    note = upload.fields.get("message", "").strip()
    source = f"Attachment: {upload.filename}"
    if note:
        source += f"\nCustomer note: {note}"
    try:
        rfq = ConversationStart.model_validate({
            "customer_name": upload.fields.get("customer_name"),
            "customer_email": upload.fields.get("customer_email"),
            "browser_key": upload.fields.get("browser_key"),
            "message": source,
        })
    except ValidationError as exc:
        raise HTTPException(422, "Check your company name and email.") from exc
    try:
        if os.getenv("SIMULATE_MODEL_429") == "all":
            raise SalesExtractionError("Attachment extraction is unavailable (simulated 429).")
        extraction = await SalesAgent().extract_attachment(upload.data, upload.media_type, note)
    except SalesExtractionError as exc:
        raise HTTPException(
            503, "The Sales Agent could not read this attachment. Try another file or type your RFQ.",
        ) from exc
    return await _capture_rfq(rfq, extraction, model, has_attachment=True)


async def _capture_rfq(
    request: ConversationStart, extraction: SalesExtraction | None, model: Model | None, *, has_attachment: bool = False,
) -> ConversationReply:
    history = await run_in_threadpool(_history, request.browser_key, request.customer_email)
    clarification = missing_fields(extraction, history) if extraction is not None else []
    conversation = Conversation(
        token=secrets.token_urlsafe(32),
        status="parked" if extraction is None else "clarification" if clarification else "received",
        rfq_id=str(uuid4()),
        rfq_date=date.today(),
        customer=Customer(name=request.customer_name, email=request.customer_email),
        original_message=request.message,
        extraction=extraction,
        has_attachment=has_attachment,
        clarification=clarification,
    )
    if conversation.status == "received":
        await _review_captured_rfq(conversation, model, request.message)
    await run_in_threadpool(_insert, conversation, request.browser_key)
    return await run_in_threadpool(_public_reply, conversation)


@router.get("/review/escalations", response_model=list[Escalation])
def pending_escalations(
    response: Response,
    authorization: Annotated[str | None, Header()] = None,
) -> list[Escalation]:
    response.headers["Cache-Control"] = "no-store"
    reviewer_token = os.getenv("REVIEWER_ACCESS_TOKEN")
    if not reviewer_token or not authorization or not secrets.compare_digest(
        authorization.encode(), f"Bearer {reviewer_token}".encode(),
    ):
        raise HTTPException(404, "Not found.")
    with _store() as database:
        rows = database.execute(
            "SELECT payload FROM conversations WHERE status = 'escalated' ORDER BY rowid"
        ).fetchall()
    return [
        escalation for (payload,) in rows
        if (escalation := Conversation.model_validate_json(payload).escalation) is not None
    ]


@router.get("/{token}", response_model=ConversationReply)
def read_conversation(token: str, response: Response) -> ConversationReply:
    response.headers["Cache-Control"] = "no-store"
    return _public_reply(_get(token))


@router.post("/{token}/park", status_code=204)
def park_conversation(token: str) -> Response:
    _get(token)
    with _store() as database:
        database.execute(
            "UPDATE conversations SET status = 'parked' WHERE token = ? AND status = 'clarification'",
            (token,),
        )
    return Response(status_code=204)


def _finish_reply(conversation: Conversation) -> ConversationReply:
    return _public_reply(_finish(conversation))


@router.post("/{token}/clarify", response_model=ConversationReply)
async def answer_clarification(token: str, answer: ClarificationAnswer, model: CoreModel) -> ConversationReply:
    conversation = await run_in_threadpool(_get, token)
    if conversation.status not in {"clarification", "parked"}:
        return await run_in_threadpool(_public_reply, conversation)

    if conversation.extraction is None:
        conversation.extraction = await _extract(RFQRequest(
            customer_name=conversation.customer.name, customer_email=conversation.customer.email,
            message=conversation.original_message,
        ))
        if conversation.extraction is None:
            return await run_in_threadpool(_public_reply, conversation)
        conversation.clarification = missing_fields(conversation.extraction)
        if conversation.clarification:
            conversation.status = "clarification"
            return await run_in_threadpool(_finish_reply, conversation)

    corrected = None
    confirmed_history = confirms_suggestions(answer.message)
    if not confirmed_history and conversation.clarification:
        message = answer.message
        if len(conversation.clarification) == 1:
            name = conversation.clarification[0].name
            if name == "quantity" and re.fullmatch(r"[1-9]\d*(?:,\d{3})*", message):
                message = f"quantity: {message}"
            elif name == "thickness_mm" and re.fullmatch(r"\d+(?:\.\d+)?", message):
                message = f"{message} mm"
        parts = [line.description for line in conversation.extraction.line_items if line.description]
        corrected = await _extract(RFQRequest(
            customer_name=conversation.customer.name,
            customer_email=conversation.customer.email,
            message=message,
        ), feedback=f"Extract only explicitly confirmed details for the named parts. Previous part descriptions: {parts}")
        if corrected is None:
            conversation.status = "parked"
            return await run_in_threadpool(_finish_reply, conversation)

    conversation.extraction = apply_answer(conversation, corrected)
    if missing_fields(conversation.extraction):
        conversation.status = "escalated"
        conversation.escalation = unresolved_escalation(conversation, answer.message)
    else:
        conversation.status = "received"
        message = f"{conversation.original_message}\nClarification answer: {answer.message}"
        if confirmed_history:
            message += f"\nCustomer-confirmed specifications: {conversation.extraction.model_dump_json()}"
        await _review_captured_rfq(conversation, model, message)
    conversation.clarification = []
    return await run_in_threadpool(_finish_reply, conversation)
