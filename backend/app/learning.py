"""Learn bounded price adjustments from Reviewer edits on matched ERP parts."""

import re
import sqlite3
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from app.contracts import DraftQuote, Escalation, PartMatch, PolicyRuleId

LEARNABLE = frozenset({"PR-02", "PR-03", "PR-04", "PR-05", "PR-07"})

# Head nouns used by the ERP parts catalogue. A part outside this vocabulary
# stays in its own scope rather than matching on a material or a dimension.
PART_NOUNS = re.compile(
    r"\b(bracket|plate|panel|channel|gusset|support|housing|guide|mount|bearing|enclosure)s?\b",
    re.IGNORECASE,
)


def part_family(match: PartMatch) -> str:
    nouns = PART_NOUNS.findall(match.name)
    return nouns[-1].casefold() if nouns else match.erp_part_id


class LearnedRule(BaseModel):
    id: int
    customer_email: str
    rule_id: PolicyRuleId
    part_family: str
    adjustment: Decimal
    source_rfq_id: str
    source_decision: str
    created_at: datetime
    times_fired: int
    undone_at: datetime | None


class LearnedPanelItem(LearnedRule):
    customer_name: str | None


def create_learned_rules_table(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS learned_rules (
        id INTEGER PRIMARY KEY, customer_email TEXT NOT NULL, rule_id TEXT NOT NULL,
        part_family TEXT NOT NULL, adjustment TEXT NOT NULL, source_rfq_id TEXT NOT NULL,
        source_decision TEXT NOT NULL, created_at TEXT NOT NULL,
        times_fired INTEGER NOT NULL DEFAULT 0, undone_at TEXT)""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS active_learned_scope
        ON learned_rules(customer_email, rule_id, part_family) WHERE undone_at IS NULL""")


def record_reviewer_edit(
    db: sqlite3.Connection, escalation: Escalation, unit_prices: list[Decimal], decided_at: str,
) -> None:
    failed = {check.rule_id for check in escalation.failed_rules}
    if not failed <= LEARNABLE:
        return
    draft = escalation.draft_quote
    adjustments = []
    for line, edited in zip(draft.line_items, unit_prices, strict=True):
        if not line.unit_price or line.part_match is None:
            return  # A relative edit cannot be recovered from a missing or zero price.
        adjustments.append(edited / line.unit_price - 1)
    adjustment = sum(adjustments, Decimal(0)) / len(adjustments)
    if adjustment == 0:
        return

    for rule_id in sorted(failed):
        families = set()
        for line in draft.line_items:
            if rule_id == "PR-05":
                from app.guardrails import rush_days_short
                shortfall = rush_days_short(draft, line)
                if shortfall is None or shortfall <= 0:
                    continue
            families.add(part_family(line.part_match))
        for family in sorted(families):
            scope = (draft.customer.email.casefold(), rule_id, family)
            # The latest edit replaces the previous adjustment in this scope.
            # Preserve its source and usage count in the decision history.
            db.execute("""UPDATE learned_rules SET undone_at = ? WHERE
                       customer_email = ? AND rule_id = ? AND part_family = ? AND undone_at IS NULL""",
                       (decided_at, *scope))
            db.execute("""INSERT INTO learned_rules
                       (customer_email, rule_id, part_family, adjustment, source_rfq_id, source_decision, created_at)
                       VALUES (?, ?, ?, ?, ?, 'edit', ?)""", (*scope, str(adjustment), escalation.rfq_id, decided_at))


def active_rules(db: sqlite3.Connection, draft: DraftQuote, failed_ids: set[str]) -> list[LearnedRule]:
    families = {part_family(line.part_match) for line in draft.line_items if line.part_match}
    rows = db.execute("""SELECT * FROM learned_rules WHERE customer_email = ? AND undone_at IS NULL
                      ORDER BY id""", (draft.customer.email.casefold(),))
    return [LearnedRule.model_validate(dict(row)) for row in rows
            if row["rule_id"] in LEARNABLE & failed_ids and row["part_family"] in families]


def mark_rules_fired(db: sqlite3.Connection, rule_ids: set[int]) -> bool:
    """Use a consistent set of active Learned Rules, including across server workers."""
    if not rule_ids:
        return False
    db.execute("BEGIN IMMEDIATE")
    placeholders = ",".join("?" for _ in rule_ids)
    where = f"id IN ({placeholders}) AND undone_at IS NULL"
    ids = tuple(rule_ids)
    if db.execute(f"SELECT COUNT(*) FROM learned_rules WHERE {where}", ids).fetchone()[0] != len(ids):
        return False
    db.execute(f"UPDATE learned_rules SET times_fired = times_fired + 1 WHERE {where}", ids)
    return True
