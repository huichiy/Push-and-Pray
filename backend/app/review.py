"""Reviewer decisions and durable, capability-linked Customer status."""

import json
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter, model_validator

from app.contracts import DraftQuote, Escalation, NonBlank, Quotation
from app.learning import (
    LearnedPanelItem, LearnedRule, TrustThreshold, active_rules, create_learned_rules_table, create_trust_tables,
    mark_rules_fired, part_family, record_reviewer_edit, record_trust_decision,
)
from app.price_fixes import PRICE_FIX_DECLINED, PriceFixProposal
from app.rfq_responses import PriceChoice, PriceChoiceAction

PRICE_CHOICE_RESULT = TypeAdapter(Quotation | Escalation)


class ReviewDecision(BaseModel):
    action: Literal["approve", "edit", "reject"]
    reviewer: NonBlank
    note: str = Field(default="", max_length=4000)
    unit_prices: list[Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]] | None = None

    @model_validator(mode="after")
    def require_edit_prices(self):
        if (self.action == "edit") != (self.unit_prices is not None):
            raise ValueError("Supply unit prices only for Edit price")
        return self


class ReviewStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            create_learned_rules_table(db)
            create_trust_tables(db)
            db.execute("""CREATE TABLE IF NOT EXISTS reviews (
                rfq_id TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL,
                escalation TEXT NOT NULL, decision TEXT, quotation TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS price_choices (
                token TEXT PRIMARY KEY, proposal TEXT NOT NULL, decision TEXT)""")
            if db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'customer_price_picks'").fetchone() is None:
                db.execute("""CREATE TABLE customer_price_picks (
                    id INTEGER PRIMARY KEY, token TEXT NOT NULL UNIQUE, email TEXT NOT NULL,
                    action TEXT NOT NULL CHECK (action IN ('accept', 'decline')))""")
                db.execute("CREATE INDEX customer_price_picks_email ON customer_price_picks (email)")
                # Older rows only have offer order, so use it for their initial history.
                for row in db.execute("SELECT token, decision FROM price_choices WHERE decision IS NOT NULL ORDER BY rowid"):
                    decision = PRICE_CHOICE_RESULT.validate_json(row["decision"])
                    declined = isinstance(decision, Escalation) and any(
                        attempt.outcome == PRICE_FIX_DECLINED for attempt in decision.fix_attempts
                    )
                    self._record_price_pick(db, row["token"], decision, "decline" if declined else "accept")

    @staticmethod
    def _record_price_pick(
        db: sqlite3.Connection, token: str, decision: Quotation | Escalation, action: PriceChoiceAction,
    ) -> None:
        customer = decision.draft_quote.customer if isinstance(decision, Escalation) else decision.customer
        db.execute(
            "INSERT INTO customer_price_picks (token, email, action) VALUES (?, ?, ?)",
            (token, customer.email.casefold(), action),
        )

    def price_choice_reply(self, proposal: PriceFixProposal, token: str) -> PriceChoice:
        quotation = Quotation.from_draft_quote(proposal.candidate)
        with self.connect() as db:
            previous = db.execute(
                "SELECT action FROM customer_price_picks WHERE email = ? AND token != ? ORDER BY id DESC LIMIT 1",
                (quotation.customer.email.casefold(), token),
            ).fetchone()
        preferred_action = previous["action"] if previous is not None else None
        choice = PriceChoice.for_quotation(quotation, token, preferred_action)
        if proposal.learned_rules:
            choice.message = proposal.customer_message
            if proposal.offers_standard_lead_time:
                choice.actions = ("accept", "standard", "decline")
                choice.standard_lead_time = True
        return choice

    def register_price_choice(self, proposal: PriceFixProposal, *, token: str | None = None) -> str:
        token = token or secrets.token_urlsafe(32)
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO price_choices VALUES (?, ?, NULL)", (token, proposal.model_dump_json()))
        return token

    def price_choice_result(self, token: str) -> Quotation | Escalation | None:
        with self.connect() as db:
            row = db.execute("SELECT decision FROM price_choices WHERE token = ?", (token,)).fetchone()
        if row is None:
            raise KeyError(token)
        return PRICE_CHOICE_RESULT.validate_json(row["decision"]) if row["decision"] is not None else None

    def price_choice(self, token: str) -> PriceFixProposal:
        with self.connect() as db:
            row = db.execute("SELECT * FROM price_choices WHERE token = ?", (token,)).fetchone()
        if row is None:
            raise KeyError(token)
        if row["decision"] is not None:
            raise FileExistsError("This price choice has already been decided")
        return PriceFixProposal.model_validate_json(row["proposal"])

    def finish_price_choice(
        self, token: str, decision: Quotation | Escalation, *, action: PriceChoiceAction,
    ) -> str | None:
        """Commit the choice and any Escalation together, even across server workers."""
        status_token = None
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            updated = db.execute("UPDATE price_choices SET decision = ? WHERE token = ? AND decision IS NULL",
                                 (decision.model_dump_json(), token))
            if updated.rowcount != 1:
                raise FileExistsError("This price choice has already been decided")
            if action != "standard":
                self._record_price_pick(db, token, decision, action)
            if isinstance(decision, Escalation):
                status_token = secrets.token_urlsafe(32)
                db.execute("INSERT INTO reviews VALUES (?, ?, ?, NULL, NULL)",
                           (decision.rfq_id, status_token, decision.model_dump_json()))
        return status_token

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def register(self, escalation: Escalation) -> str:
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO reviews VALUES (?, ?, ?, NULL, NULL)",
                       (escalation.rfq_id, secrets.token_urlsafe(32), escalation.model_dump_json()))
            return db.execute("SELECT token FROM reviews WHERE rfq_id = ?", (escalation.rfq_id,)).fetchone()[0]

    def get(self, rfq_id: str):
        with self.connect() as db:
            row = db.execute("SELECT * FROM reviews WHERE rfq_id = ?", (rfq_id,)).fetchone()
        if row is None:
            raise KeyError(rfq_id)
        return row

    def all(self) -> list[Escalation]:
        with self.connect() as db:
            return [Escalation.model_validate_json(row[0]) for row in db.execute("SELECT escalation FROM reviews ORDER BY rowid")]

    def active_learned_rules(self, draft: DraftQuote, failed_ids: set[str]) -> list[LearnedRule]:
        with self.connect() as db:
            return active_rules(db, draft, failed_ids)

    def mark_learned_rules_fired(self, rule_ids: set[int]) -> bool:
        with self.connect() as db:
            return mark_rules_fired(db, rule_ids)

    def learned_panel(self) -> list[LearnedPanelItem]:
        with self.connect() as db:
            rows = db.execute("""SELECT rule.*,
                       json_extract(review.escalation, '$.draft_quote.customer.name') AS customer_name
                       FROM learned_rules AS rule
                       LEFT JOIN reviews AS review ON review.rfq_id = rule.source_rfq_id
                       WHERE rule.undone_at IS NULL ORDER BY rule.id DESC""")
            return [LearnedPanelItem.model_validate(dict(row)) for row in rows]

    def trust_panel(self) -> list[TrustThreshold]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM trust_thresholds WHERE undone_at IS NULL ORDER BY id DESC")
            return [TrustThreshold.from_row(row) for row in rows]

    def trust_thresholds(self, draft: DraftQuote) -> list[TrustThreshold]:
        families = {part_family(line.part_match) for line in draft.line_items if line.part_match}
        with self.connect() as db:
            rows = db.execute("SELECT * FROM trust_thresholds WHERE customer_email=? AND undone_at IS NULL",
                              (draft.customer.email.casefold(),))
            return [TrustThreshold.from_row(row) for row in rows if row["part_family"] in families]

    def mark_trust_thresholds_fired(self, ids: set[int]) -> bool:
        with self.connect() as db:
            return mark_rules_fired(db, ids, trust=True)

    def undo_trust_threshold(self, item_id: int) -> TrustThreshold:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM trust_thresholds WHERE id=?", (item_id,)).fetchone()
            if row is None:
                raise KeyError(item_id)
            if row["undone_at"] is None:
                db.execute("DELETE FROM trust_approvals WHERE customer_email=? AND rule_id=? AND part_family=?",
                           (row["customer_email"], row["rule_id"], row["part_family"]))
                row = db.execute("UPDATE trust_thresholds SET undone_at=? WHERE id=? RETURNING *",
                                 (datetime.now(UTC).isoformat(), item_id)).fetchone()
            return TrustThreshold.from_row(row)

    def undo_learned_rule(self, rule_id: int) -> LearnedRule:
        with self.connect() as db:
            row = db.execute("""UPDATE learned_rules SET undone_at = COALESCE(undone_at, ?)
                                WHERE id = ? RETURNING *""", (datetime.now(UTC).isoformat(), rule_id)).fetchone()
            if row is None:
                raise KeyError(rule_id)
            return LearnedRule.model_validate(dict(row))

    def decide(self, rfq_id: str, decision: ReviewDecision):
        with self.connect() as db:
            # Serialize decisions, including submissions from separate workers.
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM reviews WHERE rfq_id = ?", (rfq_id,)).fetchone()
            if row is None:
                raise KeyError(rfq_id)
            if row["decision"] is not None:
                raise FileExistsError("This Escalation has already been decided")
            escalation = Escalation.model_validate_json(row["escalation"])
            draft = escalation.draft_quote.model_copy(deep=True)
            before = draft.total_price
            if decision.action == "edit":
                if len(decision.unit_prices) != len(draft.line_items):
                    raise ValueError("Supply one unit price per line item")
                for line, price in zip(draft.line_items, decision.unit_prices):
                    if line.extracted.quantity.value is None:
                        raise ValueError("A quantity is required before a price can be approved")
                    line.unit_price = price
                    line.line_total = (price * line.extracted.quantity.value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                draft.total_price = sum((line.line_total for line in draft.line_items), Decimal(0))
            quotation = None
            if decision.action != "reject":
                quotation = Quotation.from_draft_quote(draft, is_demo=rfq_id.startswith("demo-"))
                if sum((line.line_total for line in quotation.line_items), Decimal(0)) != quotation.total_price:
                    raise ValueError("Line totals must equal the total price")
                if any(line.unit_price * line.quantity != line.line_total for line in quotation.line_items):
                    raise ValueError("Each line total must equal quantity times unit price")
            escalation.status = "rejected" if decision.action == "reject" else "approved"
            log = {**decision.model_dump(mode="json"), "decided_at": datetime.now(UTC).isoformat(),
                   "before_price": str(before) if before is not None else None,
                   "after_price": str(draft.total_price) if quotation else None}
            if decision.action == "edit":
                record_reviewer_edit(db, escalation, decision.unit_prices, log["decided_at"])
            record_trust_decision(db, escalation, decision.action, log["decided_at"])
            db.execute("UPDATE reviews SET escalation = ?, decision = ?, quotation = ? WHERE rfq_id = ?",
                       (escalation.model_dump_json(), json.dumps(log), quotation.model_dump_json() if quotation else None, rfq_id))
        return log

    def customer_status(self, token: str):
        with self.connect() as db:
            row = db.execute("SELECT escalation, quotation FROM reviews WHERE token = ?", (token,)).fetchone()
        if row is None:
            raise KeyError(token)
        escalation = Escalation.model_validate_json(row["escalation"])
        # Never serialize the internal Escalation or Reviewer note to this endpoint.
        return {"status": escalation.status,
                "quotation": json.loads(row["quotation"]) if row["quotation"] else None}
