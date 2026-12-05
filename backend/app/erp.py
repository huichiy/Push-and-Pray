"""Read-only ERP access. Part vectors locate IDs; SQL supplies all prices."""

import hashlib
import math
import re
from contextlib import contextmanager
from datetime import date
from typing import Protocol

import psycopg
from psycopg.rows import dict_row

from app.contracts import ExtractedFields

VECTOR_DIMENSIONS = 256


def embed_description(text: str) -> list[float]:
    """Deterministic token vectors for the mock catalogue, not semantic embeddings.

    Both seed and queries must use this encoder. A production encoder requires
    re-embedding the catalogue and tuning PR-01 against the Evaluation Set.
    """
    vector = [0.0] * VECTOR_DIMENSIONS
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        index = int.from_bytes(hashlib.sha256(token.encode()).digest()[:4], "big") % VECTOR_DIMENSIONS
        vector[index] += 1
    norm = math.sqrt(sum(value * value for value in vector))
    return [value / norm for value in vector] if norm else vector


def vector_literal(vector: list[float]) -> str:
    return "[" + ",".join(str(value) for value in vector) + "]"


class ERPReader(Protocol):
    def match_part(self, description: str, fields: ExtractedFields) -> dict | None: ...
    def costs(self, part_id: str, on: date) -> list[dict]: ...
    def past_quotes(self, part_id: str, customer_email: str, on: date) -> list[dict]: ...


class PostgresERP:
    def __init__(self, connection: psycopg.Connection):
        self.connection = connection

    def match_part(self, description: str, fields: ExtractedFields) -> dict | None:
        vector = embed_description(description)
        if not any(vector):
            return None
        return self.connection.execute(
            """SELECT id, name, standard_lead_time_days,
                      greatest(0, least(1, 1 - (embedding <=> %s::vector))) AS score
               FROM erp.parts
               WHERE embedding IS NOT NULL
                 AND (%s::text IS NULL OR lower(material) = lower(%s))
                 AND (%s::numeric IS NULL OR thickness_mm = %s)
               ORDER BY embedding <=> %s::vector, id LIMIT 1""",
            (vector_literal(vector), fields.material.value, fields.material.value,
             fields.thickness_mm.value, fields.thickness_mm.value, vector_literal(vector)),
        ).fetchone()

    def costs(self, part_id: str, on: date) -> list[dict]:
        # LEFT JOIN preserves missing prices so the Cost Agent cannot undercost a BOM.
        return self.connection.execute(
            """SELECT b.id AS bom_id, b.quantity_per_part, c.id AS component_id,
                      c.name, c.kind, p.id AS price_id, p.unit_cost,
                      history.average_price_90d, history.price_ids
               FROM erp.bom b JOIN erp.components c ON c.id = b.component_id
               LEFT JOIN LATERAL (
                   SELECT avg(h.unit_cost) AS average_price_90d,
                          array_agg(h.id ORDER BY h.effective_on) AS price_ids
                   FROM erp.component_prices h
                   WHERE h.component_id = c.id AND h.effective_on >= %s::date - 90
                     AND h.effective_on < %s::date
               ) history ON true
               LEFT JOIN LATERAL (
                   SELECT id, unit_cost FROM erp.component_prices
                   WHERE component_id = c.id AND effective_on <= %s
                   ORDER BY effective_on DESC, id DESC LIMIT 1
               ) p ON true WHERE b.part_id = %s ORDER BY b.id""",
            (on, on, on, part_id),
        ).fetchall()

    def past_quotes(self, part_id: str, customer_email: str, on: date) -> list[dict]:
        return self.connection.execute(
            """SELECT q.id AS quote_id, q.part_id AS erp_part_id, q.quantity,
                      q.unit_price, q.unit_cost, q.quoted_on
               FROM erp.past_quotes q JOIN erp.customers c ON c.id = q.customer_id
               WHERE q.part_id = %s AND lower(c.email) = lower(%s) AND q.quoted_on < %s
               ORDER BY q.quoted_on DESC, q.id DESC""",
            (part_id, customer_email, on),
        ).fetchall()


@contextmanager
def open_erp(dsn: str):
    """Use a dedicated login and one consistent, read-only snapshot per Draft Quote."""
    with psycopg.connect(dsn, row_factory=dict_row) as connection:
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        role = connection.execute("SELECT current_user AS name").fetchone()
        if role["name"] != "erp_reader":
            raise ValueError("ERP_DATABASE_URL must connect as erp_reader")
        yield PostgresERP(connection)
