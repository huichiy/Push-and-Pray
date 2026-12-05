from datetime import UTC, datetime
from decimal import Decimal

from app.contracts import Escalation
from app.fixtures import fixture_guardrail_draft_quotes
from app.guardrails import check_guardrails
from app.review import ReviewDecision, ReviewStore


def test_multiline_edit_learns_the_mean_and_replaces_only_active_scope(tmp_path):
    store = ReviewStore(tmp_path / "reviews.sqlite3")
    draft = next(d for d in fixture_guardrail_draft_quotes() if d.rfq_id.endswith("rush-deadline"))
    first = draft.line_items[0]
    second = first.model_copy(deep=True)
    first.part_match.name = "SS304 L-bracket 2mm"
    second.part_match.name = "Special P-42"
    second.part_match.erp_part_id = "ERP-42"
    draft.line_items.append(second)
    draft.total_price *= 2
    draft.total_cost *= 2
    failed = [rule for rule in check_guardrails(draft) if not rule.passed]
    assert [rule.rule_id for rule in failed] == ["PR-05"]
    escalation = Escalation(rfq_id=draft.rfq_id, draft_quote=draft, failed_rules=failed, created_at=datetime.now(UTC))
    store.register(escalation)
    store.decide(escalation.rfq_id, ReviewDecision(action="edit", reviewer="Reviewer", unit_prices=["8.40", "9.20"]))
    learned = store.active_learned_rules(draft, {"PR-05"})
    assert {rule.part_family for rule in learned} == {"bracket", "ERP-42"}
    assert all(rule.adjustment == Decimal("0.10") for rule in learned)
    assert all(rule.source_decision == "edit" and rule.source_rfq_id == escalation.rfq_id for rule in learned)
    used = {rule.id for rule in learned}
    assert store.mark_learned_rules_fired(used)

    next_draft = draft.model_copy(deep=True)
    next_draft.rfq_id = "next-rush-order"
    next_draft.line_items.pop()
    next_draft.total_cost /= 2
    next_draft.total_price /= 2
    next_escalation = Escalation(rfq_id=next_draft.rfq_id, draft_quote=next_draft, failed_rules=failed,
                                 created_at=datetime.now(UTC))
    store.register(next_escalation)
    store.decide(next_draft.rfq_id, ReviewDecision(action="edit", reviewer="Reviewer", unit_prices=["9.00"]))
    assert not store.mark_learned_rules_fired(used)
    remaining = {rule.part_family: rule for rule in store.active_learned_rules(draft, {"PR-05"})}
    assert remaining["bracket"].adjustment == Decimal("0.125")
    assert remaining["bracket"].times_fired == 0
    assert remaining["ERP-42"].times_fired == 1
