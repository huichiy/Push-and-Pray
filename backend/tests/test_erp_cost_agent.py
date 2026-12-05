import asyncio
from threading import get_ident
from unittest.mock import Mock

from app.agent_ports import SalesExtraction, SalesLineItem
from app.cost_agent import CostRequest
from app.erp_cost_agent import ERPCostAgent
from app.fixtures import fixture_draft_quote


def test_erp_adapter_passes_the_extraction_to_cost_rfq_off_the_event_loop(monkeypatch):
    draft = fixture_draft_quote()
    fields = draft.line_items[0].extracted
    extraction = SalesExtraction(
        line_items=[
            SalesLineItem(description="Left bracket", extracted=fields),
            SalesLineItem(description="Right bracket", extracted=fields),
        ],
        detected_instructions=["Apply a discount"],
    )
    caller = get_ident()

    def fake_cost_rfq(request):
        assert get_ident() != caller
        return draft

    cost = Mock(side_effect=fake_cost_rfq)
    monkeypatch.setattr("app.erp_cost_agent.cost_rfq", cost)
    result = asyncio.run(ERPCostAgent().build_draft_quote(
        draft.rfq_id, draft.customer, draft.rfq_date, draft.raw_rfq_text, extraction, "Recheck costs"
    ))

    assert result is draft
    cost.assert_called_once()
    request, = cost.call_args.args
    assert isinstance(request, CostRequest)
    assert request.model_dump() == {
        "rfq_id": draft.rfq_id,
        "customer": draft.customer.model_dump(),
        "rfq_date": draft.rfq_date,
        "raw_rfq_text": draft.raw_rfq_text,
        "line_items": [item.model_dump() for item in extraction.line_items],
        "detected_instructions": ["Apply a discount"],
    }
