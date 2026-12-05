from datetime import date
from decimal import Decimal as D

import pytest

from app.cost_agent import CostRequest, build_draft_quote
from app.erp import embed_description


def request(quantity=100):
    return CostRequest.model_validate({
        "rfq_id": "test", "customer": {"name": "Demo", "email": "quotes@example.com"},
        "rfq_date": "2026-12-05", "raw_rfq_text": "L-brackets",
        "line_items": [{"description": "SS304 L-bracket", "extracted": {
            "quantity": {"value": quantity, "confidence": 0.9},
            "material": {"value": "SS304", "confidence": 1},
            "thickness_mm": {"value": 2, "confidence": 1},
        }}],
    })


class FakeERP:
    part = {"id": "PART-001", "name": "SS304 L-bracket", "score": 0.98, "standard_lead_time_days": 7}

    def __init__(self):
        self.history = []
        self.rows = [{"bom_id": "B1", "quantity_per_part": D(1), "kind": "material",
                      "name": "SS304", "unit_cost": D(6), "price_id": "P1", "average_price_90d": D(5)}]

    def match_part(self, description, fields):
        return self.part

    def costs(self, part_id, on):
        assert part_id == "PART-001"
        return self.rows

    def past_quotes(self, part_id, customer_email, on):
        assert customer_email == "quotes@example.com"
        return self.history


def quote(identifier="Q1", quantity=100, day=1, price="8.50"):
    return dict(quote_id=identifier, erp_part_id="PART-001", quantity=quantity,
                unit_price=D(price), unit_cost=D(5), quoted_on=date(2026, 12, day))


@pytest.mark.parametrize("quantity,source", [(49, "cost_plus"), (50, "reference_quote"),
                                                 (200, "reference_quote"), (201, "cost_plus")])
def test_reference_quantity_boundaries(quantity, source):
    erp = FakeERP()
    erp.history = [quote()]
    line = build_draft_quote(request(quantity), erp).line_items[0]
    assert line.price_source == source
    assert line.unit_price == (D("8.50") if source == "reference_quote" else D(8))


def test_latest_comparable_quote_not_latest_overall_and_current_margin():
    erp = FakeERP()
    erp.history = [quote("old", day=1), quote("new", quantity=1000, day=3), quote("match", day=2, price="9")]
    draft = build_draft_quote(request(), erp)
    line = draft.line_items[0]
    assert line.reference_quote.quote_id == "match"
    assert line.most_recent_past_quote.quote_id == "new"
    assert draft.total_cost == D(600)
    assert draft.total_price == D(900)
    assert draft.margin == D(1) / 3
    assert line.reference_quote.erp_row.table == "erp.past_quotes"


def test_cost_plus_is_gross_margin_and_evidence_is_retained():
    draft = build_draft_quote(request(), FakeERP())
    assert draft.margin == D("0.25")
    line = draft.line_items[0]
    assert line.extracted.quantity.confidence == 0.9
    assert line.cost_breakdown[0].erp_row.record_id == "P1"
    assert line.cost_breakdown[0].bom_erp_row.record_id == "B1"
    assert line.cost_breakdown[0].average_price_90d == D(5)


@pytest.mark.parametrize("failure", ["part", "quantity", "bom", "price"])
def test_missing_evidence_never_produces_totals(failure):
    erp = FakeERP()
    req = request(None if failure == "quantity" else 100)
    if failure == "part":
        erp.part = None
    if failure == "bom":
        erp.rows = []
    if failure == "price":
        erp.rows[0]["unit_cost"] = None
    req.line_items.append(request().line_items[0])
    draft = build_draft_quote(req, erp)
    assert draft.total_price is None
    assert draft.total_cost is None


def test_future_history_is_not_a_reference():
    erp = FakeERP()
    erp.history = [quote(day=6)]
    assert build_draft_quote(request(), erp).line_items[0].reference_quote is None


def test_vector_encoder_is_stable_and_normalized():
    vector = embed_description("SS304 L-bracket")
    assert vector == embed_description("ss304 l bracket")
    assert sum(x * x for x in vector) == pytest.approx(1)
    assert not any(embed_description(""))
