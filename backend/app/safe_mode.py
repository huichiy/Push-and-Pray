"""Staff notices and deterministic Judgement Rules during a Core Agent outage."""

import logging
from threading import Lock

from app.agent_ports import SalesExtraction, split_rfq_instructions
from app.contracts import DraftQuote, ExtractedFields, PolicyCheckResult, PolicyRuleId
from app.price_fixes import price_history_check


MIN_PART_MATCH_SCORE = 0.80
MIN_FIELD_CONFIDENCE = 0.80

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


def _unsure_field(draft: DraftQuote, extraction: SalesExtraction | None) -> str | None:
    groups = (draft.line_items,) if extraction is None else (extraction.line_items, draft.line_items)
    for lines in groups:
        for i, line in enumerate(lines, 1):
            for name in ExtractedFields.model_fields:
                field = getattr(line.extracted, name)
                if field.value is None or field.confidence < MIN_FIELD_CONFIDENCE:
                    return f"Line {i}: {name} is missing or below {MIN_FIELD_CONFIDENCE:.2f} confidence"
    return None


def _check(rule: PolicyRuleId, name: str, failure: str | None, success: str) -> PolicyCheckResult:
    return PolicyCheckResult(rule_id=rule, name=name, passed=failure is None,
                             reason=failure or success, checked_by="code")


def safe_mode_checks(
    draft: DraftQuote, extraction: SalesExtraction | None = None, raw_text: str | None = None
) -> list[PolicyCheckResult]:
    weak_part = next((
        f"Line {i} has no Part Match at or above {MIN_PART_MATCH_SCORE:.2f}"
        for i, line in enumerate(draft.line_items, 1)
        if line.part_match is None or line.part_match.similarity_score < MIN_PART_MATCH_SCORE
    ), None)
    _, instructions = split_rfq_instructions(draft.raw_rfq_text if raw_text is None else raw_text)
    detected = instructions or draft.detected_instructions or (extraction and extraction.detected_instructions)
    return [
        _check("PR-01", "Unknown part", weak_part, "Every line has a sufficiently strong Part Match"),
        _check("PR-04", "Missing or unsure field", _unsure_field(draft, extraction),
               "All required fields have sufficient confidence"),
        price_history_check(draft),
        _check("PR-08", "Suspicious instruction", "Suspicious instruction detected in the RFQ" if detected else None,
               "No suspicious instruction detected"),
    ]
