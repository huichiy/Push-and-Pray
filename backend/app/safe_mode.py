"""Staff notices and deterministic Judgement Rules during a Core Agent outage."""

import logging
from decimal import Decimal
from threading import Lock

from app.agent_ports import SalesExtraction, split_rfq_instructions
from app.contracts import DraftQuote, DraftQuoteLineItem, ExtractedFields, PolicyCheckResult, PolicyRuleId


MIN_PART_MATCH_SCORE = 0.80
MIN_FIELD_CONFIDENCE = 0.80
COST_CHANGE_TOLERANCE = Decimal("0.02")

_active = False
_state_lock = Lock()


def notify_staff(message: str, notices: list[str]) -> None:
    logging.getLogger(__name__).warning(message)  # Telegram (#15)
    notices.append(message)


def set_safe_mode(active: bool, notices: list[str]) -> None:
    global _active
    with _state_lock:
        if _active != active:
            _active = active
            message = "Running in Safe Mode: the Core Agent model is unavailable." if active else "Safe Mode ended."
            notify_staff(message, notices)


def _history_explains_price(line: DraftQuoteLineItem) -> bool:
    if line.part_match is None or line.unit_price is None:
        return False
    part_id = line.part_match.erp_part_id
    if line.price_source == "reference_quote":
        ref = line.reference_quote
        return ref is not None and ref.erp_part_id == part_id and line.unit_price == ref.unit_price

    past = line.most_recent_past_quote
    quantity = line.extracted.quantity.value
    if line.price_source != "cost_plus" or past is None or past.erp_part_id != part_id:
        return False
    if not past.unit_cost or not past.unit_price or not quantity or not line.cost_breakdown:
        return False
    current_cost = sum(row.subtotal for row in line.cost_breakdown) / quantity
    price_ratio = line.unit_price / past.unit_price
    cost_ratio = current_cost / past.unit_cost
    return abs(price_ratio - cost_ratio) <= COST_CHANGE_TOLERANCE


def _unsure_field(draft: DraftQuote, extraction: SalesExtraction) -> str | None:
    for lines in (extraction.line_items, draft.line_items):
        for i, line in enumerate(lines, 1):
            for name in ExtractedFields.model_fields:
                field = getattr(line.extracted, name)
                if field.value is None or field.confidence < MIN_FIELD_CONFIDENCE:
                    return f"Line {i}: {name} is missing or below {MIN_FIELD_CONFIDENCE:.2f} confidence"
    return None


def _check(rule: PolicyRuleId, name: str, failure: str | None, success: str) -> PolicyCheckResult:
    return PolicyCheckResult(rule_id=rule, name=name, passed=failure is None,
                             reason=failure or success, checked_by="code")


def safe_mode_checks(draft: DraftQuote, extraction: SalesExtraction, raw_text: str) -> list[PolicyCheckResult]:
    weak_part = next((
        f"Line {i} has no Part Match at or above {MIN_PART_MATCH_SCORE:.2f}"
        for i, line in enumerate(draft.line_items, 1)
        if line.part_match is None or line.part_match.similarity_score < MIN_PART_MATCH_SCORE
    ), None)
    unexplained = next((
        f"Line {i}: ERP history does not explain the unit price within ±2%"
        for i, line in enumerate(draft.line_items, 1) if not _history_explains_price(line)
    ), None)
    _, instructions = split_rfq_instructions(raw_text)
    detected = instructions or extraction.detected_instructions or draft.detected_instructions
    return [
        _check("PR-01", "Unknown part", weak_part, "Every line has a sufficiently strong Part Match"),
        _check("PR-04", "Missing or unsure field", _unsure_field(draft, extraction),
               "All required fields have sufficient confidence"),
        _check("PR-07", "Inconsistent with history", unexplained, "ERP history supports every unit price"),
        _check("PR-08", "Suspicious instruction", "Suspicious instruction detected in the RFQ" if detected else None,
               "No suspicious instruction detected"),
    ]
