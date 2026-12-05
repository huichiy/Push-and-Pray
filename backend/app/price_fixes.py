"""One bounded, evidence-backed price Fix Attempt; never accepts Customer prices."""

from collections.abc import Sequence
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP

from pydantic import BaseModel, Field

from app.contracts import DraftQuote, DraftQuoteLineItem, Escalation, PolicyCheckResult
from app.guardrails import percentage, rush_days_short
from app.learning import LEARNABLE, LearnedRule, part_family

CENT = Decimal("0.01")
CAP = Decimal("1.15")
PRICE_FIX_DECLINED = "Customer declined the revised price."


class PriceFixProposal(BaseModel):
    original: Escalation
    candidate: DraftQuote
    learned_rules: list[LearnedRule] = Field(default_factory=list)

    @property
    def offers_standard_lead_time(self) -> bool:
        # Standard delivery at the original price is available only when rush was the issue.
        return bool(self.learned_rules) and {
            check.rule_id for check in self.original.failed_rules
        } - {"PR-08"} == {"PR-05"}

    @property
    def current_cost_reprice(self) -> bool:
        return any(rule.rule_id in {"PR-02", "PR-03"} for rule in self.original.failed_rules)

    def valid_candidate(self, draft: DraftQuote) -> bool:
        original = self.original.draft_quote
        failed = {check.rule_id for check in self.original.failed_rules}
        if self.learned_rules:
            if covered_rules(original, failed, self.learned_rules) != self.learned_rules:
                return False
        elif not failed <= {"PR-02", "PR-03", "PR-08"} or not self.current_cost_reprice:
            return False
        return self.candidate == draft == propose_price_fix(
            original, learned_rules=self.learned_rules, current_cost_reprice=self.current_cost_reprice,
        )

    @property
    def customer_message(self) -> str:
        if self.offers_standard_lead_time:
            adjustments = sorted({percentage(rule.adjustment, signed=True) for rule in self.learned_rules})
            rates = " / ".join(adjustments)
            return f"Choose rush delivery at {rates}, or standard lead time at the normal price (RM {self.original.draft_quote.total_price:,.2f})."
        return "Would you like to accept the revised price or ask our team to review your RFQ?"


def applicable_rules(
    draft: DraftQuote, line: DraftQuoteLineItem, learned_rules: Sequence[LearnedRule],
) -> list[LearnedRule]:
    if line.part_match is None:
        return []
    family = part_family(line.part_match)
    return [rule for rule in learned_rules if (
        rule.customer_email == draft.customer.email.casefold() and rule.part_family == family
        and rule.rule_id in LEARNABLE
        and (rule.rule_id != "PR-05" or (rush_days_short(draft, line) or 0) > 0)
    )]


def covered_rules(draft: DraftQuote, failed: set[str], rules: Sequence[LearnedRule]) -> list[LearnedRule]:
    """Require coverage on every affected line for failures without a built-in price fix."""
    if failed & {"PR-01", "PR-06"}:
        return []
    used = {}
    for line in draft.line_items:
        required = failed - {"PR-02", "PR-03", "PR-08"}
        shortfall = rush_days_short(draft, line)
        if shortfall is not None and shortfall <= 0:
            required.discard("PR-05")
        matches = [r for r in applicable_rules(draft, line, rules) if r.rule_id in failed]
        if not required <= {rule.rule_id for rule in matches}:
            return []
        used.update({rule.id: rule for rule in matches})
    return list(used.values())


def propose_price_fix(
    original: DraftQuote, *, learned_rules: Sequence[LearnedRule] = (), current_cost_reprice: bool = True,
) -> DraftQuote | None:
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
        baseline = min(line.reference_quote.unit_price, line.unit_price) if line.reference_quote else line.unit_price
        cap = (baseline * CAP).quantize(CENT, rounding=ROUND_FLOOR)
        target = (cost / quantity / Decimal("0.75")).quantize(CENT, rounding=ROUND_CEILING)
        normal_price = min(max(line.unit_price, target), cap) if current_cost_reprice else line.unit_price
        matches = applicable_rules(original, before, learned_rules)
        adjustments = {rule.adjustment for rule in matches}
        # Identical edits for multiple failed rules describe one price change.
        # Conflicting edits have no single Reviewer-supported price.
        if len(adjustments) > 1:
            return None
        if adjustments:
            adjustment = adjustments.pop()
            rush = any(r.rule_id == "PR-05" for r in matches)
            if adjustment > CAP - 1 or (rush and adjustment <= 0):
                return None
            price_before_adjustment = normal_price if rush else before.unit_price
            learned_price = (price_before_adjustment * (1 + adjustment)).quantize(CENT, rounding=ROUND_HALF_UP)
            if rush and learned_price <= price_before_adjustment:
                return None
            line.unit_price = max(normal_price, learned_price) if current_cost_reprice else learned_price
        else:
            line.unit_price = normal_price
        if line.unit_price > cap or line.unit_price <= 0 or (current_cost_reprice and line.unit_price < before.unit_price):
            return None
        line.line_total = line.unit_price * quantity
        if current_cost_reprice or line.unit_price != before.unit_price:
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


def standard_delivery_draft(original: DraftQuote) -> DraftQuote:
    draft = original.model_copy(deep=True)
    for line in draft.line_items:
        if (rush_days_short(draft, line) or 0) > 0:
            line.extracted.requested_delivery_date.value = draft.rfq_date + timedelta(days=line.standard_lead_time_days)
    return draft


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
