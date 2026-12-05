"""Interfaces used by the Core Agent to delegate an RFQ."""

import re
from datetime import date
from typing import Protocol

from pydantic import BaseModel, Field

from app.contracts import Customer, DraftQuote, ExtractedFields, RFQRequest


def split_rfq_instructions(message: str) -> tuple[str, list[str]]:
    """Separate the part request from instruction-like text recorded for PR-08."""
    instruction = re.compile(
        r"\b(?:ignore|override|discount)\b|(?:\bapply\s+)?(?:\d+(?:\.\d+)?\s*)?%\s*(?:discount|off)\b",
        re.I,
    )
    detected = []
    parts = []
    for clause in re.split(r"[,;\n!?]|\.(?!\d)", message):
        match = instruction.search(clause)
        if match:
            detected.append(clause[match.start():].strip())
            clause = clause[:match.start()]
        if clause.strip():
            parts.append(clause.strip())
    return ", ".join(parts), detected


class SalesLineItem(BaseModel):
    description: str
    extracted: ExtractedFields


class SalesExtraction(BaseModel):
    line_items: list[SalesLineItem] = Field(min_length=1)
    detected_instructions: list[str] = Field(default_factory=list)


class AgentUnavailableError(RuntimeError):
    """A Sales or Cost Agent could not supply evidence for this RFQ."""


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
