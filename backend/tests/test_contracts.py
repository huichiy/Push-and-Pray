from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.contracts import DraftQuote, ExtractedFields
from app.fixtures import fixture_draft_quote


def test_fixture_draft_quote_validates_and_computes_margin():
    draft_quote = fixture_draft_quote()
    payload = draft_quote.model_dump_json()

    assert DraftQuote.model_validate_json(payload) == draft_quote
    assert draft_quote.margin == Decimal("0.25")
    assert draft_quote.model_dump(mode="json")["margin"] == "0.25"


def test_margin_is_undefined_for_an_unpriced_draft():
    draft_quote = fixture_draft_quote()

    assert draft_quote.model_copy(update={"total_price": None}).margin is None
    assert draft_quote.model_copy(update={"total_price": Decimal("0")}).margin is None


def test_missing_fields_and_confidence_bounds():
    assert ExtractedFields().quantity.value is None
    assert ExtractedFields().quantity.confidence == 0

    with pytest.raises(ValidationError):
        ExtractedFields.model_validate({"quantity": {"value": 100, "confidence": 1.01}})
