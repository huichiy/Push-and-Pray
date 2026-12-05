"""Run the arithmetic Policy Rules using validated thresholds and named metrics."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from operator import ge, gt, le, lt
from typing import TYPE_CHECKING, Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.contracts import DraftQuote, DraftQuoteLineItem, NonBlank, PolicyCheckResult, PolicyRuleId

if TYPE_CHECKING:
    from app.learning import TrustThreshold
    from app.price_fixes import PriceFixProposal

Threshold = Annotated[Decimal, Field(allow_inf_nan=False)]


class Operator(StrEnum):
    LT = "<"
    LE = "<="
    GT = ">"
    GE = ">="


class RuleClass(StrEnum):
    SAFETY = "Safety"
    RELAXABLE = "Relaxable"
    FIXABLE = "Fixable"


COMPARISONS = {Operator.LT: lt, Operator.LE: le, Operator.GT: gt, Operator.GE: ge}


@dataclass(frozen=True)
class Measurement:
    value: Decimal | None
    reason: str


def percentage(value: Decimal, *, signed: bool = False) -> str:
    spec = "+.2f" if signed else ".2f"
    return f"{value * 100:{spec}}".rstrip("0").rstrip(".") + "%"


def margin(draft_quote: DraftQuote) -> Measurement:
    value = draft_quote.margin
    if value is None:
        return Measurement(None, "Margin requires a cost and nonzero price")
    return Measurement(value, f"Margin {percentage(value)}")


def price_spike(draft_quote: DraftQuote) -> Measurement:
    largest_increase = Decimal(0)
    reason = "No increase in material or bought-out item prices"
    for line in draft_quote.line_items:
        for item in line.cost_breakdown:
            if item.kind == "processing":
                continue
            name = item.name or item.erp_row.record_id
            current, average = item.current_price, item.average_price_90d
            if current is None or average is None:
                return Measurement(None, f"{name} requires a current price and 90-day average")
            if average == 0:
                if current > 0:
                    return Measurement(Decimal("Infinity"), f"{name} RM {current:.2f} vs RM 0.00 90-day average")
                continue

            increase = (current - average) / average
            if increase > largest_increase:
                largest_increase = increase
                reason = f"{name} {percentage(increase, signed=True)} vs 90-day average"
    return Measurement(largest_increase, reason)


def rush_days_short(draft_quote: DraftQuote, line: DraftQuoteLineItem) -> int | None:
    deadline = line.extracted.requested_delivery_date.value
    if deadline is None or line.standard_lead_time_days is None:
        return None
    return line.standard_lead_time_days - (deadline - draft_quote.rfq_date).days


def rush_deadline(draft_quote: DraftQuote) -> Measurement:
    delivery_days = []
    for line in draft_quote.line_items:
        short = rush_days_short(draft_quote, line)
        if short is None:
            return Measurement(None, f"{line.description} requires a requested delivery date and standard lead time")
        delivery_days.append((short, line.standard_lead_time_days))

    short, standard = max(delivery_days)
    return Measurement(Decimal(short), f"{standard - short} days requested, standard lead time {standard}")


def total_price(draft_quote: DraftQuote) -> Measurement:
    value = draft_quote.total_price
    if value is None:
        return Measurement(None, "Draft Quote total price is missing")
    return Measurement(value, f"Total RM {value:,.2f}")


METRICS: dict[str, Callable[[DraftQuote], Measurement]] = {
    "margin": margin,
    "price_spike": price_spike,
    "rush_deadline": rush_deadline,
    "total_price": total_price,
}


class Guardrail(BaseModel):
    """Threshold data and the Draft Quote inputs read by the registered metric."""

    model_config = ConfigDict(revalidate_instances="always")

    id: PolicyRuleId
    name: NonBlank
    metric: NonBlank
    inputs: list[NonBlank] = Field(min_length=1)
    operator: Operator
    threshold: Threshold
    hard_floor: Threshold | None = None
    scope_overrides: dict[NonBlank, Threshold] = Field(default_factory=dict)
    rule_class: RuleClass

    @model_validator(mode="after")
    def validate_settings(self) -> Self:
        if self.metric not in METRICS:
            raise ValueError(f"Unknown Guardrail metric: {self.metric}")
        if self.id == "PR-06" and self.rule_class is not RuleClass.SAFETY:
            raise ValueError("PR-06 must be a Safety rule")
        if self.rule_class is RuleClass.SAFETY and (self.hard_floor is not None or self.scope_overrides):
            raise ValueError("Safety rules cannot have a hard floor or scope overrides")
        if self.scope_overrides and self.rule_class is not RuleClass.RELAXABLE:
            raise ValueError("Only Relaxable rules allow scope overrides")
        if self.hard_floor is not None:
            crosses_floor = lt if self.operator in (Operator.LT, Operator.LE) else gt
            if any(crosses_floor(value, self.hard_floor) for value in (self.threshold, *self.scope_overrides.values())):
                raise ValueError("Thresholds cannot cross the hard floor")
        return self


DEFAULT_GUARDRAILS = (
    Guardrail(
        id="PR-02",
        name="Low margin",
        metric="margin",
        inputs=["total_price", "total_cost"],
        operator=Operator.LT,
        threshold=Decimal("0.15"),
        hard_floor=Decimal("0.10"),
        rule_class=RuleClass.RELAXABLE,
    ),
    Guardrail(
        id="PR-03",
        name="Price spike",
        metric="price_spike",
        inputs=[
            "line_items.cost_breakdown.kind",
            "line_items.cost_breakdown.current_price",
            "line_items.cost_breakdown.average_price_90d",
        ],
        operator=Operator.GT,
        threshold=Decimal("0.10"),
        rule_class=RuleClass.FIXABLE,
    ),
    Guardrail(
        id="PR-05",
        name="Rush deadline",
        metric="rush_deadline",
        inputs=[
            "rfq_date",
            "line_items.extracted.requested_delivery_date.value",
            "line_items.standard_lead_time_days",
        ],
        operator=Operator.GT,
        threshold=Decimal(0),
        rule_class=RuleClass.FIXABLE,
    ),
    Guardrail(
        id="PR-06",
        name="High value",
        metric="total_price",
        inputs=["total_price"],
        operator=Operator.GT,
        threshold=Decimal("50000"),
        rule_class=RuleClass.SAFETY,
    ),
)


def trusted_margin(
    draft: DraftQuote, thresholds: Sequence["TrustThreshold"],
) -> tuple[PolicyCheckResult, set[int]] | None:
    from app.learning import part_family

    margin_rule = next(rule for rule in DEFAULT_GUARDRAILS if rule.id == "PR-02")
    if any(line.part_match is None for line in draft.line_items):
        return None
    families = {part_family(line.part_match) for line in draft.line_items}
    records = [row for row in thresholds if row.rule_id == "PR-02" and row.threshold is not None
               and row.customer_email == draft.customer.email.casefold() and row.part_family in families]
    if families != {row.part_family for row in records}:
        return None
    overrides = {
        f"{row.customer_email}|{row.rule_id}|{row.part_family}":
            max(margin_rule.hard_floor, min(margin_rule.threshold, row.threshold))
        for row in records
    }
    # The Draft Quote margin is aggregate. It must clear the strictest approved scope.
    strictest = max(overrides, key=overrides.get)
    scoped = margin_rule.model_copy(update={"scope_overrides": overrides})
    result, = check_guardrails(draft, scope=strictest, rules=[scoped])
    if not result.passed:
        return None
    result.reason += f" meets the Trust Threshold of {percentage(overrides[strictest])}."
    return result, {row.id for row in records}


def check_guardrails(
    draft_quote: DraftQuote,
    scope: str | None = None,
    *,
    rules: Sequence[Guardrail] = DEFAULT_GUARDRAILS,
    price_fix_original: DraftQuote | None = None,
    accepted_price_fix: "PriceFixProposal | None" = None,
) -> list[PolicyCheckResult]:
    """Run all Guardrails. PR-02 and PR-06 use Draft Quote totals.

    PR-03 inspects each eligible cost row and reports the largest price increase.
    PR-05 checks each line and reports the greatest lead-time shortfall in calendar days.
    """
    valid_offer = accepted_price_fix is not None and accepted_price_fix.valid_candidate(draft_quote)
    results = []
    for configured_rule in rules:
        rule = Guardrail.model_validate(configured_rule)
        threshold = rule.threshold if scope is None else rule.scope_overrides.get(scope, rule.threshold)
        measurement = METRICS[rule.metric](draft_quote)
        passed = measurement.value is not None and not COMPARISONS[rule.operator](
            measurement.value, threshold
        )
        if rule.id == "PR-03" and not passed and measurement.value is not None and price_fix_original is not None:
            from app.price_fixes import valid_price_fix
            if (valid_offer and accepted_price_fix.current_cost_reprice) or valid_price_fix(price_fix_original, draft_quote):
                passed = True
                measurement = Measurement(measurement.value, measurement.reason + "; resolved by a capped re-price on recorded current costs")
        if (rule.id == "PR-05" and not passed and measurement.value is not None and valid_offer
                and any(r.rule_id == "PR-05" for r in accepted_price_fix.learned_rules)):
            passed = True
            measurement = Measurement(measurement.value, measurement.reason + "; Customer accepted the learned rush surcharge")
        results.append(
            PolicyCheckResult(
                rule_id=rule.id,
                name=rule.name,
                passed=passed,
                reason=" ".join(measurement.reason.split()),
                checked_by="code",
            )
        )
    return results
