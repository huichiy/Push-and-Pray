"""One bounded, evidence-backed price Fix Attempt; never accepts Customer prices."""

from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP

from pydantic import BaseModel

from app.contracts import DraftQuote, Escalation, PolicyCheckResult

CENT = Decimal("0.01")
CAP = Decimal("1.15")
PRICE_FIX_DECLINED = "Customer declined the revised price."


class PriceFixProposal(BaseModel):
    original: Escalation
    candidate: DraftQuote


def propose_price_fix(original: DraftQuote) -> DraftQuote | None:
    candidate = original.model_copy(deep=True)
    total_cost = Decimal(0)
    for before, line in zip(original.line_items, candidate.line_items):
        quantity = line.extracted.quantity.value
        if not quantity or not line.part_match or line.unit_price is None or not line.cost_breakdown:
            return None
        if any(row.subtotal != (row.quantity * row.unit_cost).quantize(CENT, rounding=ROUND_HALF_UP)
               for row in line.cost_breakdown):
            return None
        if any(row.kind != "processing" and row.current_price != row.unit_cost for row in line.cost_breakdown):
            return None
        cost = sum((row.subtotal for row in line.cost_breakdown), Decimal(0))
        total_cost += cost
        baseline = line.reference_quote.unit_price if line.reference_quote else line.unit_price
        cap = (baseline * CAP).quantize(CENT, rounding=ROUND_FLOOR)
        target = (cost / quantity / Decimal("0.75")).quantize(CENT, rounding=ROUND_CEILING)
        line.unit_price = min(max(line.unit_price, target), cap)
        if line.unit_price < before.unit_price:
            return None
        line.line_total = line.unit_price * quantity
        line.price_source = "cost_plus"
    if total_cost != original.total_cost:
        return None
    candidate.total_price = sum((line.line_total for line in candidate.line_items), Decimal(0))
    if candidate.margin is None or candidate.margin < Decimal("0.15"):
        return None
    return candidate


def valid_price_fix(original: DraftQuote, candidate: DraftQuote) -> bool:
    expected = propose_price_fix(original)
    return expected is not None and expected == candidate


def price_history_check(draft: DraftQuote) -> PolicyCheckResult:
    """Q52: compare percentage price and recorded unit-cost changes, within 2 points."""
    passed = True
    for line in draft.line_items:
        history = line.reference_quote or line.most_recent_past_quote
        if history is None:
            continue
        quantity = line.extracted.quantity.value
        if not quantity or not history.unit_cost or not history.unit_price or line.unit_price is None:
            passed = False
            break
        current_cost = sum((row.subtotal for row in line.cost_breakdown), Decimal(0)) / quantity
        price_change = line.unit_price / history.unit_price - 1
        cost_change = current_cost / history.unit_cost - 1
        if abs(price_change - cost_change) > Decimal("0.02"):
            passed = False
            break
    return PolicyCheckResult(
        rule_id="PR-07", name="Inconsistent with history", passed=passed, checked_by="code",
        reason="Recorded cost changes explain the re-price within two percentage points."
        if passed else "The re-price is not explained within two percentage points by recorded cost changes.",
    )
