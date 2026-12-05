import asyncio
from datetime import date

import psycopg

from app.agent_ports import SalesExtraction
from app.contracts import Customer, DraftQuote
from app.core_agent import CoreAgentError
from app.cost_agent import CostRequest, cost_rfq


class ERPCostAgent:
    """The ERP Cost Agent uses deterministic code and ignores reflection feedback."""

    async def build_draft_quote(
        self,
        rfq_id: str,
        customer: Customer,
        rfq_date: date,
        raw_rfq_text: str,
        extraction: SalesExtraction,
        feedback: str | None,
    ) -> DraftQuote:
        try:
            request = CostRequest(
                rfq_id=rfq_id,
                customer=customer,
                rfq_date=rfq_date,
                raw_rfq_text=raw_rfq_text,
                **extraction.model_dump(),
            )
            return await asyncio.to_thread(cost_rfq, request)
        except (psycopg.Error, ValueError) as exc:
            # TODO(#16): Park the RFQ when ERP costing cannot complete.
            raise CoreAgentError("The ERP Cost Agent could not complete the Draft Quote.") from exc
