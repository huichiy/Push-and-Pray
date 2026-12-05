"""Interfaces used by the Core Agent to delegate an RFQ."""

from datetime import date
from typing import Protocol

from pydantic import BaseModel, Field

from app.contracts import Customer, DraftQuote, ExtractedFields, RFQRequest


class SalesLineItem(BaseModel):
    description: str
    extracted: ExtractedFields


class SalesExtraction(BaseModel):
    line_items: list[SalesLineItem] = Field(min_length=1)
    detected_instructions: list[str] = Field(default_factory=list)


class SalesAgent(Protocol):
    async def extract(self, rfq: RFQRequest, feedback: str | None) -> SalesExtraction: ...


class CostAgent(Protocol):
    async def build_draft_quote(
        self,
        rfq_id: str,
        customer: Customer,
        rfq_date: date,
        raw_rfq_text: str,
        extraction: SalesExtraction,
        feedback: str | None,
    ) -> DraftQuote: ...
