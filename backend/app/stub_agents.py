"""Deterministic stand-ins for the Sales Agent (#4) and Cost Agent (#5)."""

import re
from datetime import date, datetime
from decimal import Decimal

from app.agent_ports import SalesExtraction, SalesLineItem
from app.contracts import (
    Customer, DraftQuote, DraftQuoteLineItem, ExtractedField, ExtractedFields, RFQRequest,
)
from app.fixtures import fixture_draft_quote


def _delivery_date(text: str) -> date | None:
    match = re.search(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}\s+[a-zA-Z]+\s+\d{4})\b", text)
    if match:
        for fmt in ("%Y-%m-%d", "%d %B %Y", "%d %b %Y"):
            try:
                return datetime.strptime(match[0], fmt).date()
            except ValueError:
                continue
    return None


def _field[T](value: T | None) -> ExtractedField[T]:
    return ExtractedField(value=value, confidence=1 if value is not None else 0)


class StubSalesAgent:
    """Read the single-line demo RFQ until the Sales Agent lands in #4."""

    async def extract(self, rfq: RFQRequest, feedback: str | None) -> SalesExtraction:
        instruction = re.compile(
            r"\b(?:ignore|override|discount)\b|(?:\bapply\s+)?(?:\d+(?:\.\d+)?\s*)?%\s*(?:discount|off)\b",
            re.I,
        )
        detected = []
        parts = []
        for clause in re.split(r"[,;\n!?]|\.(?!\d)", rfq.message):
            match = instruction.search(clause)
            if match:
                detected.append(clause[match.start():].strip())
                clause = clause[:match.start()]
            if clause.strip():
                parts.append(clause.strip())
        description = ", ".join(parts)
        material = re.search(r"\bSS\s*304\b", description, re.I)
        thickness = re.search(r"\b(\d+(?:\.\d+)?)\s*mm\b", description, re.I)
        quantity = re.search(
            r"\b([1-9]\d*)\s*(?=pcs\b|pieces\b|units\b|SS\s*304\b|(?:mounting )?brackets?\b)",
            description, re.I,
        )
        mm = float(thickness[1]) if thickness else None
        extracted = ExtractedFields(
            material=_field("SS304" if material else None),
            thickness_mm=_field(mm if mm and mm > 0 else None),
            quantity=_field(int(quantity[1]) if quantity else None),
            requested_delivery_date=_field(_delivery_date(description)),
        )
        return SalesExtraction(
            line_items=[SalesLineItem(description=description, extracted=extracted)],
            detected_instructions=detected,
        )


class StubCostAgent:
    """Price the demo bracket from fixture ERP rows until #5 lands."""

    async def build_draft_quote(
        self,
        rfq_id: str,
        customer: Customer,
        rfq_date: date,
        raw_rfq_text: str,
        extraction: SalesExtraction,
        feedback: str | None,
    ) -> DraftQuote:
        template = fixture_draft_quote().line_items[0]
        fixture_quantity = template.extracted.quantity.value
        assert fixture_quantity and template.unit_price is not None
        lines: list[DraftQuoteLineItem] = []
        total_cost = Decimal(0)
        total_price = Decimal(0)
        for item in extraction.line_items:
            quantity = item.extracted.quantity.value
            if (
                quantity is None
                or item.extracted.material.value != "SS304"
                or not re.search(r"\bbrackets?\b", item.description, re.I)
            ):
                lines.append(DraftQuoteLineItem(description=item.description, extracted=item.extracted))
                continue
            line = template.model_copy(deep=True)
            line.description = item.description
            line.extracted = item.extracted
            line.line_total = template.unit_price * quantity
            total_price += line.line_total
            if not fixture_quantity / 2 <= quantity <= fixture_quantity * 2:
                line.reference_quote = None
                line.price_source = "cost_plus"
            for row in line.cost_breakdown:
                row.quantity = row.quantity * quantity / fixture_quantity
                row.subtotal = row.unit_cost * row.quantity
                total_cost += row.subtotal
            lines.append(line)

        priced = all(line.line_total is not None for line in lines)
        return DraftQuote(
            rfq_id=rfq_id,
            customer=customer,
            rfq_date=rfq_date,
            raw_rfq_text=raw_rfq_text,
            detected_instructions=extraction.detected_instructions,
            line_items=lines,
            total_cost=total_cost if priced else None,
            total_price=total_price if priced else None,
        )
