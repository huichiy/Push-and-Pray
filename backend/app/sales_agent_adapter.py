import asyncio
import os

from app.agent_ports import AgentUnavailableError, SalesExtraction, SalesLineItem, split_rfq_instructions
from app.contracts import RFQRequest
from app.sales_agent import SalesAgent, SalesExtraction as CapturedRFQ, SalesExtractionError


class RealSalesAgent:
    """Map Sales output to the Core Agent port.

    A dash marks a missing description. It satisfies the Cost Request's nonblank
    field and has no searchable tokens, so the ERP returns no Part Match.
    """

    def __init__(
        self, captured: CapturedRFQ | None = None, *, has_attachment: bool = False,
        retry_delays: tuple[float, float] = (0.5, 1.0),
    ):
        self.captured = captured
        self.has_attachment = has_attachment
        self.retry_delays = retry_delays

    async def extract_live(self, rfq: RFQRequest, feedback: str | None = None) -> CapturedRFQ:
        if os.getenv("SIMULATE_MODEL_429") == "all":
            raise AgentUnavailableError("Sales extraction is unavailable (simulated 429).")
        agent = SalesAgent()
        for attempt in range(len(self.retry_delays) + 1):
            try:
                return await agent.extract(rfq, feedback)
            except SalesExtractionError as exc:
                if attempt == len(self.retry_delays):
                    raise AgentUnavailableError("Sales extraction is unavailable after retries.") from exc
                await asyncio.sleep(self.retry_delays[attempt])

    async def extract(self, rfq: RFQRequest, feedback: str | None) -> SalesExtraction:
        # A one-time upload cannot be re-read from its filename or optional note.
        if self.captured is not None and (feedback is None or self.has_attachment):
            extraction = self.captured
        else:
            extraction = await self.extract_live(rfq, feedback)
        _, detected = split_rfq_instructions(rfq.message)
        return SalesExtraction(
            line_items=[
                SalesLineItem(description=line.description or "—", extracted=line.extracted)
                for line in extraction.line_items
            ],
            detected_instructions=detected,
        )
