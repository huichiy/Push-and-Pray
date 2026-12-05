from app.agent_ports import SalesExtraction, SalesLineItem, split_rfq_instructions
from app.contracts import RFQRequest
from app.core_agent import CoreAgentError
from app.sales_agent import SalesAgent, SalesExtraction as CapturedRFQ, SalesExtractionError


class RealSalesAgent:
    """Map Sales output to the Core Agent port.

    A dash marks a missing description. It satisfies the Cost Request's nonblank
    field and has no searchable tokens, so the ERP returns no Part Match.
    """

    def __init__(self, captured: CapturedRFQ | None = None, *, has_attachment: bool = False):
        self.captured = captured
        self.has_attachment = has_attachment

    async def extract(self, rfq: RFQRequest, feedback: str | None) -> SalesExtraction:
        try:
            # A one-time upload cannot be re-read from its filename or optional note.
            extraction = self.captured if self.captured is not None and (feedback is None or self.has_attachment) else (
                await SalesAgent().extract(rfq, feedback)
            )
        except SalesExtractionError as exc:
            # TODO(#16): Park the RFQ when the Sales Agent cannot extract it.
            raise CoreAgentError("The Sales Agent could not extract the RFQ.") from exc
        _, detected = split_rfq_instructions(rfq.message)
        return SalesExtraction(
            line_items=[
                SalesLineItem(description=line.description or "—", extracted=line.extracted)
                for line in extraction.line_items
            ],
            detected_instructions=detected,
        )
