"""Persist RFQs awaiting recovery in the review database."""

import secrets
from datetime import UTC, datetime
from sqlite3 import Connection

from app.contracts import RFQRequest


class ParkRFQ(Exception):
    def __init__(self, rfq_id: str, reason: str):
        super().__init__(reason)
        self.rfq_id = rfq_id
        self.reason = reason


def create_parked_table(db: Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS parked_rfqs (
        rfq_id TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL, request TEXT NOT NULL,
        reason TEXT NOT NULL, created_at TEXT NOT NULL)""")


def save_parked(db: Connection, park: ParkRFQ, rfq: RFQRequest) -> str:
    token = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO parked_rfqs (rfq_id, token, request, reason, created_at) VALUES (?, ?, ?, ?, ?)",
        (park.rfq_id, token, rfq.model_dump_json(), park.reason, datetime.now(UTC).isoformat()),
    )
    return token
