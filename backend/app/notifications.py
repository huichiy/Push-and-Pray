"""Send staff updates after RFQ decisions. Telegram never receives Customer RFQ text."""

import logging
import os
from collections.abc import Iterable

import httpx
from fastapi import BackgroundTasks

from app.contracts import Escalation, Quotation
from app.evaluation_replay import current_tape


async def send_message(message: str) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id or current_tape.get() is not None:
        return
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            response = await client.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": chat_id, "text": message, "disable_web_page_preview": True},
            )
            response.raise_for_status()
            if not response.json().get("ok"):
                raise ValueError("Telegram declined the message")
    except Exception as exc:
        # httpx exception strings include the request URL, which contains the bot token.
        logging.getLogger(__name__).warning("Telegram notification failed (%s)", type(exc).__name__)


def notify_decision(
    tasks: BackgroundTasks, decision: object = None, notices: Iterable[str] = (),
) -> None:
    if current_tape.get() is not None:
        return
    for notice in notices:
        tasks.add_task(send_message, f"🟠 {notice}")
    if isinstance(decision, Quotation):
        tasks.add_task(send_message, f"🟢 Quotation sent to {decision.customer.name}. "
                       f"RFQ {decision.rfq_id} · RM {decision.total_price:,.2f}")
    elif isinstance(decision, Escalation):
        url = (os.getenv("FRONTEND_URL") or "http://localhost:3000").rstrip("/")
        tasks.add_task(send_message, f"🔴 Escalation for {decision.draft_quote.customer.name}. "
                       f"RFQ {decision.rfq_id}\n{url}/review")
