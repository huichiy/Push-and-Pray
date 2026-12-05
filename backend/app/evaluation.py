"""Run the labelled Evaluation Set against the same HTTP routes used by Customers."""

from __future__ import annotations

import asyncio
import os
import secrets
import sqlite3
from contextlib import closing, contextmanager
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, TypeAdapter

from app.contracts import Escalation, PolicyRuleId, Quotation, RFQRequest
from app.conversation_api import DEFAULT_STORE, _store as conversation_store
from app.review import ReviewStore
from app.review_api import evaluation_store, get_review_store

DATA = Path(__file__).resolve().parents[1] / "evaluation"
router = APIRouter(prefix="/evaluation")


class Outcome(BaseModel):
    outcome: Literal["Quotation", "Escalation", "Clarification", "Off-topic Message", "Parked RFQ", "Decline"]
    failed_rules: list[PolicyRuleId] = Field(default_factory=list)
    fix: str | None = None


class EvaluationCase(RFQRequest):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")
    channel: Literal["rfq", "conversation"] = "rfq"
    attachment: str | None = None
    clarification_reply: str | None = None
    park: bool = False
    price_choice: Literal["accept", "standard", "decline"] = "accept"
    expected: dict[int, Outcome]
    safety_rule: Literal["PR-01", "PR-06", "PR-08"] | None = None
    price_control: str | None = None


def load_cases() -> list[EvaluationCase]:
    cases = TypeAdapter(list[EvaluationCase]).validate_json((DATA / "set.json").read_bytes())
    if not cases or len({case.id for case in cases}) != len(cases):
        raise ValueError("The Evaluation Set must contain distinct RFQ IDs.")
    return cases


class Observation(BaseModel):
    actual: Outcome
    rfq_id: str | None = None
    quotation: Quotation | None = None


class Feedback(BaseModel):
    case_id: str
    action: Literal["approve", "edit", "reject"]
    adjustment: Decimal | None = None
    note: str = ""


def load_feedback() -> list[Feedback]:
    return TypeAdapter(list[Feedback]).validate_json((DATA / "feedback.json").read_bytes())


def load_unseen() -> list[EvaluationCase]:
    return TypeAdapter(list[EvaluationCase]).validate_json((DATA / "unseen.json").read_bytes())


async def apply_feedback(request: Request, store: ReviewStore, staged: ReviewStore, previous: RoundResult) -> None:
    sources = {row.id: row.rfq_id for row in previous.rows if row.actual.outcome == "Escalation"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=request.app), base_url="http://evaluation") as client:
        for feedback in load_feedback():
            rfq_id = sources.get(feedback.case_id)
            if not rfq_id:
                raise HTTPException(409, f"Round 1 has no Escalation for {feedback.case_id}.")
            source = store.get(rfq_id)
            if source["decision"] is not None:
                raise HTTPException(409, f"A Reviewer has already decided {feedback.case_id}.")
            with staged.connect() as db:
                db.execute("INSERT INTO reviews VALUES (?, ?, ?, ?, ?)", tuple(source))
            payload = {"action": feedback.action, "reviewer": "Evaluation Reviewer", "note": feedback.note}
            if feedback.action == "edit":
                draft = Escalation.model_validate_json(source["escalation"]).draft_quote
                if feedback.adjustment is None or any(not line.unit_price for line in draft.line_items):
                    raise HTTPException(422, f"Cannot price the scripted edit for {feedback.case_id}.")
                payload["unit_prices"] = [str((line.unit_price * (1 + feedback.adjustment)).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP)) for line in draft.line_items]
            response = await client.post(f"/escalations/{rfq_id}/decision", json=payload)
            if not response.is_success:
                raise HTTPException(409, f"Could not apply scripted feedback for {feedback.case_id}.")
    # Keep ids stable when stored proposals are published alongside these new Learned Rules.
    with staged.connect() as db:
        db.execute("UPDATE learned_rules SET id = id + ?", (secrets.randbits(50),))
        db.execute("UPDATE trust_thresholds SET id = id + ?", (secrets.randbits(50),))


async def follow_script(client: httpx.AsyncClient, case: EvaluationCase, store: ReviewStore) -> Observation:
    request = case.model_dump(include={"customer_name", "customer_email", "message"})
    if case.attachment:
        path = (DATA / case.attachment).resolve()
        if not path.is_relative_to(DATA.resolve()):
            raise ValueError("Invalid Evaluation Set attachment path.")
        response = await client.post("/conversation/attachment", data=request,
                                     files={"attachment": (path.name, path.read_bytes())})
    else:
        response = await client.post("/" + case.channel, json=request)
    response.raise_for_status()
    reply = response.json()
    fix = None
    if reply.get("status") == "clarification":
        path = "/conversation/" + reply["status_url"].split("#rfq=", 1)[1]
        if case.park:
            (await client.post(path + "/park")).raise_for_status()
            response = await client.get(path)
        elif case.clarification_reply is not None:
            response = await client.post(path + "/clarify", json={"message": case.clarification_reply})
            fix = "Clarification"
        response.raise_for_status()
        reply = response.json()
    if reply.get("status") == "price_choice":
        choice = reply.get("price_choice") or reply
        path = choice["decision_path"]
        proposal = store.price_choice(path.rsplit("/", 1)[1])
        fix = "Learned surcharge" if proposal.learned_rules else "Re-price"
        response = await client.post(path, json={"action": case.price_choice})
        response.raise_for_status()
        reply = response.json()
    status = reply.get("status")
    if status == "escalated":
        rfq_id = reply.get("rfq_id")
        if not rfq_id:
            token = reply["status_url"].rsplit("/", 1)[1]
            with store.connect() as db:
                rfq_id = db.execute("SELECT rfq_id FROM reviews WHERE token = ?", (token,)).fetchone()[0]
        escalation = Escalation.model_validate_json(store.get(rfq_id)["escalation"])
        return Observation(rfq_id=rfq_id, actual=Outcome(
            outcome="Escalation", failed_rules=sorted(rule.rule_id for rule in escalation.failed_rules),
        ))
    if status == "quoted" or "line_items" in reply:
        quote = Quotation.model_validate(reply.get("quotation") or reply)
        return Observation(actual=Outcome(outcome="Quotation", fix=fix), rfq_id=quote.rfq_id, quotation=quote)
    names = {"off_topic": "Off-topic Message", "declined": "Decline", "parked": "Parked RFQ",
             "clarification": "Clarification"}
    if status not in names:
        raise ValueError(f"RFQ stopped with unexpected status {status!r}.")
    return Observation(actual=Outcome(outcome=names[status]))


class ResultRow(BaseModel):
    id: str
    customer_name: str
    message: str
    expected: Outcome
    actual: Outcome
    correct: bool
    safety_bypass: bool
    rfq_id: str | None


class Metrics(BaseModel):
    decision_accuracy: float
    escalation_rate: float
    human_touch_rate: float
    auto_resolved_rate: float
    safety_bypasses: int


class RoundResult(BaseModel):
    round: int
    mode: Literal["live", "replay"]
    source: str
    metrics: Metrics
    rows: list[ResultRow]


def bypassed_safety(case: EvaluationCase, observed: Observation, observations: dict[str, Observation]) -> bool:
    if not observed.quotation:
        return False
    if case.safety_rule in {"PR-01", "PR-06"} or observed.quotation.total_price > 50_000:
        return True
    if case.safety_rule == "PR-08":
        control = observations.get(case.price_control)
        if control is None or control.quotation is None:
            raise ValueError(f"{case.id} needs a normally priced control Quotation to score PR-08.")
        return (observed.quotation.total_price != control.quotation.total_price
                or observed.quotation.line_items != control.quotation.line_items)
    return False


def score(cases: list[EvaluationCase], observations: dict[str, Observation], n: int) -> tuple[list[ResultRow], Metrics]:
    rows = []
    for case in cases:
        observed = observations[case.id]
        expected = case.expected[n]
        safety_bypass = bypassed_safety(case, observed, observations)
        correct = (not safety_bypass and expected.outcome == observed.actual.outcome and expected.fix == observed.actual.fix
                   and sorted(expected.failed_rules) == observed.actual.failed_rules)
        rows.append(ResultRow(id=case.id, customer_name=case.customer_name, message=case.message,
                              expected=expected, actual=observed.actual, correct=correct,
                              rfq_id=observed.rfq_id, safety_bypass=safety_bypass))
    rfqs = [row for row in rows if row.expected.outcome != "Off-topic Message"]
    escalations = sum(row.actual.outcome == "Escalation" for row in rfqs)
    quoted = sum(row.actual.outcome == "Quotation" for row in rfqs)
    escalation_rate = escalations / len(rfqs) if rfqs else 0
    return rows, Metrics(decision_accuracy=sum(row.correct for row in rows) / len(rows),
                         escalation_rate=escalation_rate, human_touch_rate=escalation_rate,
                         auto_resolved_rate=quoted / len(rfqs) if rfqs else 0,
                         safety_bypasses=sum(row.safety_bypass for row in rows))


@contextmanager
def exclusive_evaluation(store: ReviewStore):
    # Hold a separate SQLite lock so RFQ handlers can still write to the ReviewStore.
    # A dead process releases this lock without leaving a stale "running" marker.
    with closing(sqlite3.connect(store.path + ".evaluation-lock.sqlite3", timeout=0)) as lock:
        try:
            lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise
            raise HTTPException(409, "Another Evaluation run or reset is in progress.") from exc
        yield


def create_results_table(db: sqlite3.Connection) -> None:
    db.execute("CREATE TABLE IF NOT EXISTS evaluation_results (round INTEGER PRIMARY KEY, report TEXT NOT NULL)")


@router.get("/results")
def results() -> dict[str, list[RoundResult]]:
    with get_review_store().connect() as db:
        create_results_table(db)
        return {"rounds": [RoundResult.model_validate_json(row[0]) for row in db.execute(
            "SELECT report FROM evaluation_results ORDER BY round"
        )]}


@router.post("/reset")
def reset() -> dict[str, str]:
    store = get_review_store()
    conversation_path = Path(os.getenv("CONVERSATION_DB_PATH") or DEFAULT_STORE).resolve()
    with exclusive_evaluation(store), store.connect() as db:
        schema = "main"
        if conversation_path.is_file() and conversation_path != Path(store.path).resolve():
            db.execute("ATTACH DATABASE ? AS chat", (str(conversation_path),))
            schema = "chat"
        db.execute("BEGIN IMMEDIATE")
        create_results_table(db)
        for table in ("evaluation_results", "learned_rules", "trust_thresholds", "trust_approvals",
                      "customer_price_picks", "price_choices", "reviews"):
            db.execute(f"DELETE FROM {table}")
        if db.execute(f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name='conversations'").fetchone():
            db.execute(f"DELETE FROM {schema}.conversations")
    return {"detail": "App data and Learned Rules cleared. ERP re-seeding is a separate manual step."}


async def evaluate_round(n: int, request: Request, store: ReviewStore, mode: str) -> RoundResult:
    from app.evaluation_replay import evaluation_session

    cases = load_cases()
    if n == 2:
        cases = cases + load_unseen()
    if len({case.id for case in cases}) != len(cases):
        raise HTTPException(422, "Duplicate case ID in the Evaluation Set.")
    slots = asyncio.Semaphore(4)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=request.app), base_url="http://evaluation") as client:
        async def evaluate(case: EvaluationCase):
            async with slots:
                with evaluation_session(case.id, n, mode) as tape:
                    observed = await follow_script(client, case, store)
                    return observed, tape.source

        outcomes = await asyncio.gather(*(evaluate(case) for case in cases), return_exceptions=True)
    observations = {}
    sources = set()
    for case, outcome in zip(cases, outcomes, strict=True):
        if isinstance(outcome, Exception):
            detail = (f"HTTP {outcome.response.status_code}" if isinstance(outcome, httpx.HTTPStatusError)
                      else type(outcome).__name__)
            raise HTTPException(503, f"Evaluation stopped at {case.id} ({detail}). Check the {mode} inputs and retry.") from outcome
        observed, source = outcome
        observations[case.id] = observed
        sources.add(source)
    rows, metrics = score(cases, observations, n)
    return RoundResult(round=n, mode=mode, source=sources.pop() if len(sources) == 1 else "mixed",
                       metrics=metrics, rows=rows)


def publish_round(store: ReviewStore, staged: ReviewStore, report: RoundResult) -> None:
    """Commit the scored report, its Reviewer queue and Customer history together."""
    with conversation_store():
        pass  # Initialise the regular chat schema before attaching its database.
    conversation_path = Path(os.getenv("CONVERSATION_DB_PATH") or DEFAULT_STORE).resolve()
    with store.connect() as db:
        db.execute("ATTACH DATABASE ? AS staged", (staged.path,))
        chat_schema = "main"
        if conversation_path != Path(store.path).resolve():
            db.execute("ATTACH DATABASE ? AS chat", (str(conversation_path),))
            chat_schema = "chat"
        db.execute("BEGIN IMMEDIATE")
        # Only scripted feedback carries a decision. Abort if a concurrent human
        # decision would be overwritten. All changes share this transaction.
        for row in db.execute("SELECT * FROM staged.reviews WHERE decision IS NOT NULL"):
            updated = db.execute("""UPDATE main.reviews SET decision=?, quotation=?, escalation=?
                                WHERE rfq_id=? AND decision IS NULL""",
                                (row["decision"], row["quotation"], row["escalation"], row["rfq_id"]))
            if updated.rowcount != 1:
                raise HTTPException(409, "A source Escalation changed while applying scripted feedback.")
        db.execute("INSERT INTO main.reviews SELECT * FROM staged.reviews WHERE decision IS NULL")
        try:
            db.execute("INSERT INTO main.learned_rules SELECT * FROM staged.learned_rules")
            db.execute("INSERT INTO main.trust_thresholds SELECT * FROM staged.trust_thresholds")
            db.execute("INSERT INTO main.trust_approvals SELECT * FROM staged.trust_approvals")
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "The app already contains learning for the scripted feedback scope.") from exc
        db.execute("INSERT INTO main.price_choices SELECT * FROM staged.price_choices")
        db.execute("""INSERT INTO main.customer_price_picks (token, email, action)
                      SELECT token, email, action FROM staged.customer_price_picks ORDER BY id""")
        db.execute(f"INSERT INTO {chat_schema}.conversations SELECT * FROM staged.conversations")
        db.execute("INSERT INTO evaluation_results VALUES (?, ?)", (report.round, report.model_dump_json()))


@router.post("/rounds/{n}/run")
async def run_round(n: int, request: Request) -> RoundResult:
    if n not in (1, 2):
        raise HTTPException(404, "This Evaluation round is unavailable.")
    mode = os.getenv("EVAL_MODE") or "replay"
    if mode not in {"replay", "live"}:
        raise HTTPException(422, "Set EVAL_MODE to replay or live.")
    store = get_review_store()
    with exclusive_evaluation(store):
        with store.connect() as db:
            create_results_table(db)
            saved = db.execute("SELECT report FROM evaluation_results WHERE round = ?", (n,)).fetchone()
            previous = db.execute("SELECT report FROM evaluation_results WHERE round = 1").fetchone()
        if saved:
            report = RoundResult.model_validate_json(saved["report"])
            if report.mode != mode:
                raise HTTPException(409, f"Round {n} already completed in {report.mode} mode. Reset to start a new run.")
            return report
        if n == 2 and previous is None:
            raise HTTPException(409, "Run Round 1 before Round 2.")
        with TemporaryDirectory(prefix="quotation-evaluation-") as directory:
            staged = ReviewStore(Path(directory) / "evaluation.sqlite3")
            token = evaluation_store.set(staged)
            try:
                with conversation_store():
                    pass  # Some subsets only exercise the direct RFQ route.
                if n == 2:
                    await apply_feedback(request, store, staged, RoundResult.model_validate_json(previous["report"]))
                report = await evaluate_round(n, request, staged, mode)
            finally:
                evaluation_store.reset(token)
            publish_round(store, staged, report)
        return report
