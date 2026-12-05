"""Customer-facing RFQ decisions and the single live Clarification."""

import re
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.contracts import (
    Customer, DraftQuote, DraftQuoteLineItem, Escalation, ExtractedField, FixAttempt, PolicyCheckResult,
    Quotation,
)
from app.price_fixes import PriceFixProposal
from app.rfq_responses import HoldingReply, PriceChoice
from app.sales_agent import SalesExtraction, SalesLineItem

type FieldName = Literal["description", "material", "thickness_mm", "quantity", "requested_delivery_date"]
type FieldValue = str | int | float | date
type StoredStatus = Literal["clarification", "parked", "received", "escalated", "quoted", "price_choice"]

MIN_CONFIDENCE = 0.75
LABELS: dict[FieldName, str] = {
    "description": "part description",
    "material": "material",
    "thickness_mm": "thickness in mm",
    "quantity": "quantity",
    "requested_delivery_date": "requested delivery date",
}
OFF_TOPIC = "We quote sheet-metal fabrication and conveyor parts. Tell me what part you need and I can help with an RFQ."
DECLINE = "Thanks for asking. We make sheet-metal and conveyor parts, so we’re unable to quote this request."
HOLDING_REPLY = "Thanks. Our team will review your RFQ. Use the status link to check for updates."

METAL_FABRICATION = re.compile(
    r"\b(?:sheet[- ]metal|steel|stainless|alumini?um|titanium|conveyor|"
    r"metal parts?|weld\w*|ss\s*\d{3})\b",
    re.I,
)
PART = re.compile(r"\b(?:brackets?|mounting plates?|panels?|gussets?|channels?|shafts?|hinges?|rollers?)\b", re.I)
CLEARLY_OUTSIDE = re.compile(
    r"\b(?:plastic injection mould(?:ing|ed)?|plastic injection mold(?:ing|ed)?|"
    r"injection[- ](?:moulded|molded) plastic|plastic parts?|electronics assembly|"
    r"printed circuit boards?|pcbs?|software development|wooden furniture)\b",
    re.I,
)
UNRELATED = re.compile(
    r"\b(?:pizza|burgers?|coffee|lunch|dinner|food delivery|weather|football|jokes?)\b|"
    r"^\s*(?:hi|hello|hey|thanks|thank you|good (?:morning|afternoon|evening))[.!?\s]*$|"
    r"^\s*(?:how are you|who are you|what do you (?:do|make|quote))\b",
    re.I,
)
RFQ_LANGUAGE = re.compile(
    r"\b(?:rfq|quote|quotation|need|order|buy|make|fabricat\w*|manufactur\w*|build|supply|pcs|pieces)\b",
    re.I,
)


def message_intent(message: str) -> Literal["rfq", "off_topic", "declined"]:
    if METAL_FABRICATION.search(message):
        return "rfq"
    if CLEARLY_OUTSIDE.search(message):
        return "declined"
    if UNRELATED.search(message) and not PART.search(message):
        return "off_topic"
    return "rfq"


class ClarificationField(BaseModel):
    line_index: int
    name: FieldName
    suggestion: FieldValue | None = None


class Conversation(BaseModel):
    token: str
    status: StoredStatus
    rfq_id: str
    rfq_date: date
    customer: Customer
    original_message: str
    extraction: SalesExtraction | None
    has_attachment: bool = False
    clarification: list[ClarificationField] = Field(default_factory=list)
    escalation: Escalation | None = None
    quotation: Quotation | None = None
    price_proposal: PriceFixProposal | None = None
    price_choice_token: str | None = None


class ConversationReply(BaseModel):
    status: StoredStatus | Literal["off_topic", "declined"]
    message: str
    status_url: str | None = None
    extraction: SalesExtraction | None = None
    quotation: Quotation | None = Field(default=None, exclude_if=lambda value: value is None)
    price_choice: PriceChoice | None = Field(default=None, exclude_if=lambda value: value is None)


def _field(line: SalesLineItem, name: FieldName) -> ExtractedField:
    if name == "description":
        return ExtractedField(value=line.description, confidence=line.description_confidence)
    return getattr(line.extracted, name)


def _confident(field: ExtractedField) -> bool:
    return field.value is not None and field.confidence >= MIN_CONFIDENCE


def looks_like_rfq(message: str, extraction: SalesExtraction) -> bool:
    return bool(METAL_FABRICATION.search(message) or PART.search(message) or RFQ_LANGUAGE.search(message)) or any(
        _field(line, name).value is not None
        for line in extraction.line_items
        for name in LABELS
    )


def _part_key(line: SalesLineItem) -> str:
    return " ".join(re.findall(r"[^\W_]+", (line.description or "").casefold()))


def missing_fields(
    extraction: SalesExtraction, history: Sequence[SalesExtraction] = (),
) -> list[ClarificationField]:
    candidates = {}
    for previous in history:
        for line in previous.line_items:
            if _part_key(line):
                candidates.setdefault(_part_key(line), line)

    fields = []
    for index, line in enumerate(extraction.line_items):
        for name in LABELS:
            if _confident(_field(line, name)):
                continue
            previous = candidates.get(_part_key(line))
            suggestion = None
            if previous:
                prior = _field(previous, name)
                if _confident(prior) and (name != "requested_delivery_date" or prior.value >= date.today()):
                    suggestion = prior.value
            fields.append(ClarificationField(line_index=index, name=name, suggestion=suggestion))
    return fields


def customer_reply(
    conversation: Conversation, outcome: HoldingReply | Quotation | PriceChoice | None = None,
) -> ConversationReply:
    status = conversation.status
    status_url = f"/#rfq={conversation.token}"
    if isinstance(outcome, HoldingReply):
        return ConversationReply(status="escalated", message=HOLDING_REPLY, status_url=outcome.status_path)
    if isinstance(outcome, Quotation):
        return ConversationReply(
            status="quoted", message="Your Quotation is ready.", status_url=status_url,
            extraction=conversation.extraction, quotation=outcome,
        )
    if isinstance(outcome, PriceChoice):
        return ConversationReply(
            status="price_choice", message=outcome.message, status_url=status_url,
            extraction=conversation.extraction, price_choice=outcome,
        )
    if status == "parked" and not conversation.clarification:
        message = "We’ve saved your RFQ. Reply here to try again when our system is available."
    elif status == "received":
        message = "I’ve captured your RFQ details."
    else:
        fields = []
        for field in conversation.clarification:
            label = LABELS[field.name]
            if len(conversation.extraction.line_items) > 1:
                line = conversation.extraction.line_items[field.line_index]
                part = line.description or f"part {field.line_index + 1}"
                label = f"{label} for {part}"
            if field.suggestion is not None:
                label += f" (previously {field.suggestion})"
            fields.append(label)
        message = "Could you confirm the following for this RFQ? " + "; ".join(fields) + "."
        if all(field.suggestion is not None for field in conversation.clarification):
            message += " Reply yes to use those values, or tell me what changed."
    return ConversationReply(
        status=status, message=message, status_url=status_url, extraction=conversation.extraction,
    )


def confirms_suggestions(answer: str) -> bool:
    return re.fullmatch(r"\s*(?:yes(?:,?\s+please)?|same(?: as last time)?|correct)[.!]?\s*", answer, re.I) is not None


def apply_answer(conversation: Conversation, answer: SalesExtraction | None) -> SalesExtraction:
    extraction = conversation.extraction.model_copy(deep=True)
    answered_lines = answer.line_items if answer else []
    for target in conversation.clarification:
        line = extraction.line_items[target.line_index]
        candidates = (
            answered_lines if len(extraction.line_items) == 1 and len(answered_lines) == 1 else
            [item for item in answered_lines if _part_key(line) and _part_key(line) == _part_key(item)]
        )
        if answer is None:
            value = target.suggestion
        elif len(candidates) == 1 and _confident(_field(candidates[0], target.name)):
            value = _field(candidates[0], target.name).value
        else:
            value = None
        if value is None:
            continue
        if target.name == "description":
            line.description = str(value)
            line.description_confidence = 1
        else:
            field_type = type(_field(line, target.name))
            setattr(line.extracted, target.name, field_type(value=value, confidence=1))
    return extraction


def unresolved_escalation(conversation: Conversation, answer: str) -> Escalation:
    draft_quote = DraftQuote(
        rfq_id=conversation.rfq_id,
        customer=conversation.customer,
        line_items=[
            DraftQuoteLineItem(description=line.description or "Unconfirmed part", extracted=line.extracted)
            for line in conversation.extraction.line_items
        ],
        rfq_date=conversation.rfq_date,
        raw_rfq_text=f"{conversation.original_message}\nClarification answer: {answer}",
    )
    return Escalation(
        rfq_id=draft_quote.rfq_id,
        draft_quote=draft_quote,
        failed_rules=[
            PolicyCheckResult(
                rule_id="PR-04",
                name="Missing or unsure field",
                passed=False,
                reason="Required RFQ details are still unconfirmed after one Clarification",
                checked_by="code",
            )
        ],
        fix_attempts=[FixAttempt(
            description="Asked the Customer to confirm the missing or unsure RFQ details",
            outcome="One reply was received and required details were still unconfirmed",
        )],
        created_at=datetime.now(UTC),
    )
