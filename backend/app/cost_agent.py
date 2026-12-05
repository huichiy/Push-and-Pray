"""Build internal Draft Quotes from extracted fields and ERP evidence."""

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import os

from pydantic import BaseModel, Field

from app.contracts import (
    CostBreakdownLine, Customer, DraftQuote, DraftQuoteLineItem, ERPRowReference,
    ExtractedFields, NonBlank, PartMatch, PastQuote, ReferenceQuote,
)
from app.erp import ERPReader, open_erp

STANDARD_MARGIN = Decimal("0.25")


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class CostRequestLine(BaseModel):
    description: NonBlank
    extracted: ExtractedFields


class CostRequest(BaseModel):
    rfq_id: NonBlank
    customer: Customer
    rfq_date: date
    raw_rfq_text: str
    line_items: list[CostRequestLine] = Field(min_length=1)
    detected_instructions: list[str] = Field(default_factory=list)


def cost_rfq(request: CostRequest) -> DraftQuote:
    """Core Agent entry point; ERP failures propagate for parking/escalation."""
    with open_erp(os.environ["ERP_DATABASE_URL"]) as erp:
        return build_draft_quote(request, erp)


def build_draft_quote(request: CostRequest, erp: ERPReader) -> DraftQuote:
    """No sending or Policy Rule decisions: the Core Agent owns those steps."""
    lines = []
    for requested in request.line_items:
        line = DraftQuoteLineItem(description=requested.description, extracted=requested.extracted)
        lines.append(line)
        part = erp.match_part(requested.description, requested.extracted)
        if part is None or part["score"] <= 0:
            continue
        line.part_match = PartMatch(erp_part_id=part["id"], name=part["name"], similarity_score=part["score"])
        line.standard_lead_time_days = part["standard_lead_time_days"]
        line.part_erp_row = ERPRowReference(table="erp.parts", record_id=part["id"])
        quantity = requested.extracted.quantity.value
        if quantity is None:
            continue
        rows = erp.costs(part["id"], request.rfq_date)
        if not rows or any(row["unit_cost"] is None for row in rows):
            continue
        for row in rows:
            amount = row["quantity_per_part"] * quantity
            line.cost_breakdown.append(CostBreakdownLine(
                kind=row["kind"], name=row["name"], quantity=amount,
                unit_cost=row["unit_cost"], subtotal=money(amount * row["unit_cost"]),
                erp_row=ERPRowReference(table="erp.component_prices", record_id=row["price_id"]),
                bom_erp_row=ERPRowReference(table="erp.bom", record_id=row["bom_id"]),
                price_history_erp_rows=[ERPRowReference(table="erp.component_prices", record_id=identifier)
                                        for identifier in (row.get("price_ids") or [])]
                                       if row["kind"] != "processing" else [],
                current_price=row["unit_cost"] if row["kind"] != "processing" else None,
                average_price_90d=row["average_price_90d"] if row["kind"] != "processing" else None,
            ))
        history = [PastQuote(**row) for row in erp.past_quotes(part["id"], request.customer.email, request.rfq_date)]
        # Keep deterministic selection even for alternate ERPReader implementations.
        history = sorted((q for q in history if q.erp_part_id == part["id"] and q.quoted_on < request.rfq_date),
                         key=lambda q: (q.quoted_on, q.quote_id), reverse=True)
        line.most_recent_past_quote = history[0] if history else None
        line.other_past_quotes = history[1:]
        reference = next((q for q in history if q.quantity <= quantity * 2 and quantity <= q.quantity * 2), None)
        cost = sum((item.subtotal for item in line.cost_breakdown), Decimal(0))
        if reference is not None:
            line.reference_quote = ReferenceQuote(**reference.model_dump())
            line.unit_price = reference.unit_price
            line.price_source = "reference_quote"
        else:
            line.unit_price = money(cost / quantity / (1 - STANDARD_MARGIN))
            line.price_source = "cost_plus"
        line.line_total = money(line.unit_price * quantity)
    complete = all(line.line_total is not None for line in lines)
    return DraftQuote(
        rfq_id=request.rfq_id, customer=request.customer, rfq_date=request.rfq_date,
        raw_rfq_text=request.raw_rfq_text, detected_instructions=request.detected_instructions,
        line_items=lines,
        total_cost=sum((c.subtotal for line in lines for c in line.cost_breakdown), Decimal(0)) if complete else None,
        total_price=sum((line.line_total for line in lines), Decimal(0)) if complete else None,
    )
