from datetime import timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.contracts import DraftQuote, PolicyCheckResult, PolicyRuleId
from app.fixtures import fixture_draft_quote, fixture_guardrail_draft_quotes
from app.guardrails import DEFAULT_GUARDRAILS, Guardrail, check_guardrails


def result_for(draft_quote: DraftQuote, rule_id: PolicyRuleId) -> PolicyCheckResult:
    return next(result for result in check_guardrails(draft_quote) if result.rule_id == rule_id)


@pytest.mark.parametrize(("cost", "passed"), [("688", False), ("680", True), ("600", True)])
def test_low_margin_uses_draft_quote_totals(cost, passed):
    draft_quote = fixture_draft_quote()
    draft_quote.total_cost = Decimal(cost)

    assert result_for(draft_quote, "PR-02").passed is passed


@pytest.mark.parametrize(
    ("material_price", "bought_out_price", "passed", "reason"),
    [
        ("18.75", "1.05", False, "SS304 +25% vs 90-day average"),
        ("18.75", "1.50", False, "Fastener +50% vs 90-day average"),
        ("16.50", "1.10", True, "SS304 +10% vs 90-day average"),
        ("15.00", "1.00", True, "No increase in material or bought-out item prices"),
    ],
)
def test_price_spike_reports_worst_eligible_cost_row(material_price, bought_out_price, passed, reason):
    draft_quote = fixture_draft_quote()
    material, processing, bought_out_item = draft_quote.line_items[0].cost_breakdown
    material.current_price = Decimal(material_price)
    material.average_price_90d = Decimal("15.00")
    bought_out_item.current_price = Decimal(bought_out_price)
    processing.average_price_90d = Decimal("1.00")
    processing.current_price = Decimal("9.00")

    result = result_for(draft_quote, "PR-03")

    assert (result.passed, result.reason) == (passed, reason)


@pytest.mark.parametrize(("requested_days", "passed"), [(3, False), (10, True), (12, True)])
def test_rush_deadline_checks_the_tightest_line(requested_days, passed):
    draft_quote = fixture_draft_quote()
    later_line = draft_quote.line_items[0].model_copy(deep=True)
    later_line.extracted.requested_delivery_date.value = draft_quote.rfq_date + timedelta(days=requested_days)
    draft_quote.line_items.append(later_line)

    result = result_for(draft_quote, "PR-05")

    assert (result.passed, result.reason) == (
        passed,
        f"{requested_days} days requested, standard lead time 10",
    )


@pytest.mark.parametrize(("total", "passed"), [("50000.01", False), ("50000", True), ("49999.99", True)])
def test_high_value_uses_total_across_lines(total, passed):
    draft_quote = fixture_draft_quote()
    draft_quote.total_price = Decimal(total)
    first_line = draft_quote.line_items[0]
    first_line.line_total = Decimal("25000")
    second_line = first_line.model_copy(update={"line_total": draft_quote.total_price - first_line.line_total})
    draft_quote.line_items.append(second_line)

    assert result_for(draft_quote, "PR-06").passed is passed


def with_scope_override(rule_id: PolicyRuleId, threshold: str) -> Guardrail:
    rule = next(rule for rule in DEFAULT_GUARDRAILS if rule.id == rule_id)
    return Guardrail.model_validate(
        {**rule.model_dump(), "scope_overrides": {"quotes@example.com": threshold}}
    )


@pytest.mark.parametrize("threshold", ["0.13", "0.10"])
def test_scope_override_changes_only_the_matching_customer_threshold(threshold):
    draft_quote = fixture_draft_quote()
    draft_quote.total_cost = Decimal("688")
    rule = with_scope_override("PR-02", threshold)

    matching = check_guardrails(draft_quote, scope=draft_quote.customer.email, rules=[rule])
    other = check_guardrails(draft_quote, scope="other@example.com", rules=[rule])

    assert matching[0].passed
    assert not other[0].passed


@pytest.mark.parametrize(
    ("rule_id", "threshold", "error"),
    [
        ("PR-02", "0.09", "hard floor"),
        ("PR-06", "60000", "Safety"),
        ("PR-03", "0.20", "Relaxable"),
    ],
)
def test_guardrail_schema_rejects_out_of_bounds_scope_overrides(rule_id, threshold, error):
    with pytest.raises(ValidationError, match=error):
        with_scope_override(rule_id, threshold)


def test_guardrail_fixtures_report_every_pass_and_failure():
    expected_failures = {
        "demo-rfq-routine": [],
        "demo-rfq-low-margin": ["PR-02"],
        "demo-rfq-price-spike": ["PR-03"],
        "demo-rfq-rush-deadline": ["PR-05"],
        "demo-rfq-high-value": ["PR-06"],
        "demo-rfq-multiple": ["PR-02", "PR-03", "PR-05"],
    }

    actual_failures = {}
    for draft_quote in fixture_guardrail_draft_quotes():
        results = check_guardrails(draft_quote)
        assert [result.rule_id for result in results] == ["PR-02", "PR-03", "PR-05", "PR-06"]
        assert all(result.checked_by == "code" and result.reason for result in results)
        actual_failures[draft_quote.rfq_id] = [result.rule_id for result in results if not result.passed]

    assert actual_failures == expected_failures
