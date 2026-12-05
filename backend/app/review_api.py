import json
import os
from contextvars import ContextVar
from decimal import Decimal, ROUND_CEILING
from pathlib import Path

import psycopg
from fastapi import APIRouter, BackgroundTasks, HTTPException
from psycopg import sql

from app.contracts import Escalation, Quotation
from app.erp import open_erp
from app.notifications import notify_decision
from app.learning import LearnedPanelItem, LearnedRule, TrustThreshold
from app.review import ReviewDecision, ReviewStore

router = APIRouter()
_store = None
evaluation_store = ContextVar[ReviewStore | None]("evaluation_store", default=None)


def get_review_store() -> ReviewStore:
    global _store
    if (staged := evaluation_store.get()) is not None:
        return staged
    if _store is None:
        _store = ReviewStore(os.getenv("REVIEW_DATABASE_PATH", str(Path(__file__).resolve().parents[1] / "reviews.sqlite3")))
    return _store


def row_or_404(rfq_id):
    try:
        return get_review_store().get(rfq_id)
    except KeyError:
        raise HTTPException(404, "Escalation not found") from None


@router.get("/learned")
def learned_panel() -> list[LearnedPanelItem]:
    return get_review_store().learned_panel()


@router.get("/learned/trust-thresholds")
def trust_thresholds() -> list[TrustThreshold]:
    return get_review_store().trust_panel()


@router.post("/learned/trust-thresholds/{threshold_id}/undo")
def undo_trust_threshold(threshold_id: int) -> TrustThreshold:
    try:
        return get_review_store().undo_trust_threshold(threshold_id)
    except KeyError:
        raise HTTPException(404, "Trust Threshold not found") from None


@router.post("/learned/{rule_id}/undo")
def undo_learned_rule(rule_id: int) -> LearnedRule:
    try:
        return get_review_store().undo_learned_rule(rule_id)
    except KeyError:
        raise HTTPException(404, "Learned Rule not found") from None


def evidence_refs(value):
    """Only allow ERP records actually cited by this Escalation."""
    refs = set()
    if isinstance(value, dict):
        if "table" in value and "record_id" in value:
            refs.add((value["table"], value["record_id"]))
        for child in value.values():
            refs.update(evidence_refs(child))
    elif isinstance(value, list):
        for child in value:
            refs.update(evidence_refs(child))
    return refs


@router.get("/escalations/{rfq_id}/material-history")
def material_history(rfq_id: str, line_index: int = 0):
    draft = Escalation.model_validate_json(row_or_404(rfq_id)["escalation"]).draft_quote
    if line_index < 0 or line_index >= len(draft.line_items):
        raise HTTPException(404, "Line item not found")
    refs = {ref.record_id for cost in draft.line_items[line_index].cost_breakdown
            if cost.kind == "material" for ref in [cost.erp_row, *cost.price_history_erp_rows]
            if ref.table == "erp.component_prices"}
    if not refs:
        return []
    dsn = os.getenv("ERP_DATABASE_URL")
    if not dsn:
        raise HTTPException(503, "ERP price history is unavailable")
    try:
        with open_erp(dsn) as erp:
            rows = erp.connection.execute(
                "SELECT id, component_id, effective_on, unit_cost FROM erp.component_prices WHERE id = ANY(%s) ORDER BY effective_on, component_id, id",
                (sorted(refs),),
            ).fetchall()
    except (psycopg.Error, ValueError):
        raise HTTPException(503, "ERP price history is temporarily unavailable") from None
    return [{"label": f"{row['effective_on']} · {row['component_id']}", "price": str(row["unit_cost"]),
             "ref": {"table": "erp.component_prices", "record_id": row["id"]}} for row in rows]


@router.get("/escalations/{rfq_id}/evidence")
def evidence(rfq_id: str, table: str, record_id: str):
    row = row_or_404(rfq_id)
    draft = json.loads(row["escalation"])["draft_quote"]
    if (table, record_id) not in evidence_refs(draft):
        raise HTTPException(404, "This row is not cited by the Escalation")
    if table not in {"erp.parts", "erp.bom", "erp.component_prices", "erp.past_quotes"}:
        # Fixture references have no physical ERP rows. Label the captured evidence honestly.
        snapshots = [cost for line in draft["line_items"] for cost in line["cost_breakdown"]
                     if cost["erp_row"] == {"table": table, "record_id": record_id}]
        return {"source": "synthetic fixture snapshot", "table": table, "record_id": record_id, "rows": snapshots}
    if rfq_id.startswith("demo-"):
        snapshots = [quote for line in draft["line_items"]
                     for quote in [line["reference_quote"], line["most_recent_past_quote"], *line["other_past_quotes"]]
                     if quote and quote["erp_row"] == {"table": table, "record_id": record_id}]
        return {"source": "synthetic fixture snapshot", "table": table, "record_id": record_id, "rows": snapshots}
    dsn = os.getenv("ERP_DATABASE_URL")
    if not dsn:
        raise HTTPException(503, "ERP evidence is unavailable: ERP_DATABASE_URL is not configured")
    try:
        with open_erp(dsn) as erp:
            result = erp.connection.execute(
                sql.SQL("SELECT to_jsonb(r) - 'embedding' AS data FROM {} r WHERE id = %s").format(sql.Identifier(*table.split("."))),
                (record_id,),
            ).fetchone()
    except (psycopg.Error, ValueError):
        raise HTTPException(503, "ERP evidence is temporarily unavailable") from None
    if result is None:
        raise HTTPException(404, "ERP row not found")
    return {"source": "ERP", "table": table, "record_id": record_id, "row": result["data"]}


@router.get("/escalations/{rfq_id}")
def report(rfq_id: str):
    row = row_or_404(rfq_id)
    escalation = Escalation.model_validate_json(row["escalation"])
    suggested = None
    # A concrete proposal for PR-02 only; adoption still needs a human decision.
    if any(rule.rule_id == "PR-02" for rule in escalation.failed_rules):
        prices = []
        for line in escalation.draft_quote.line_items:
            quantity = line.extracted.quantity.value
            if not quantity or not line.cost_breakdown:
                break
            cost = sum((item.subtotal for item in line.cost_breakdown), Decimal(0))
            prices.append((cost / Decimal("0.85") / quantity).quantize(Decimal("0.01"), rounding=ROUND_CEILING))
        if len(prices) == len(escalation.draft_quote.line_items):
            suggested = {"description": "These unit prices restore at least 15% margin on the recorded line costs. Review the other failed rules before approving.",
                         "unit_prices": [str(price) for price in prices]}
    return {"escalation": escalation, "decisions": [json.loads(row["decision"])] if row["decision"] else [],
            "status_path": f"/status/{row['token']}", "suggested_fix": suggested,
            "confidence_threshold": None}


@router.post("/escalations/{rfq_id}/decision")
def decide(rfq_id: str, decision: ReviewDecision, background: BackgroundTasks):
    store = get_review_store()
    try:
        store.decide(rfq_id, decision)
    except KeyError:
        raise HTTPException(404, "Escalation not found") from None
    except FileExistsError as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if decision.action != "reject" and evaluation_store.get() is None:
        notify_decision(background, Quotation.model_validate_json(store.get(rfq_id)["quotation"]))
    return report(rfq_id)


@router.get("/status/{token}")
def customer_status(token: str):
    try:
        return get_review_store().customer_status(token)
    except KeyError:
        raise HTTPException(404, "Status link not found") from None
