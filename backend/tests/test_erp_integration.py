"""Opt-in: TEST_ERP_ADMIN_URL must point to an empty, disposable pgvector database."""

import os
from datetime import date
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from app.cost_agent import build_draft_quote
from app.erp import open_erp
from app.seed_erp import seed
from test_cost_agent import request


@pytest.fixture(scope="module")
def database():
    dsn = os.getenv("TEST_ERP_ADMIN_URL")
    if not dsn:
        pytest.skip("Set TEST_ERP_ADMIN_URL to a disposable pgvector database")
    with psycopg.connect(dsn) as connection:
        connection.execute((Path(__file__).resolve().parents[1] / "sql/001_erp.sql").read_text())
        connection.execute("ALTER ROLE erp_reader PASSWORD 'integration-only'")
        seed(connection, date(2026, 12, 5))
        seed(connection, date(2026, 12, 5))
    return dsn, make_conninfo(dsn, user="erp_reader", password="integration-only")


def test_seed_vector_match_sql_prices_and_customer_isolation(database):
    admin, reader = database
    with psycopg.connect(admin) as connection:
        for table, count in [("customers", 10), ("parts", 30), ("past_quotes", 100), ("component_prices", 546)]:
            assert connection.execute(f"SELECT count(*) FROM erp.{table}").fetchone()[0] == count
    with open_erp(reader) as erp:
        draft = build_draft_quote(request(), erp)
        assert draft.line_items[0].part_match.erp_part_id == "PART-001"
        assert draft.line_items[0].part_match.similarity_score == pytest.approx(1)
        assert draft.line_items[0].reference_quote.quote_id == "QUOTE-DEMO"
        assert draft.total_cost == Decimal("650")
        assert draft.total_price == Decimal("850")
        other = request()
        other.customer.email = "new@example.com"
        assert build_draft_quote(other, erp).line_items[0].reference_quote is None
        aluminium = erp.costs("PART-011", date(2026, 12, 5))[0]
        assert aluminium["unit_cost"] == Decimal("11.5")
        assert aluminium["average_price_90d"] == Decimal("10")


def test_role_cannot_write_even_with_read_only_setting_disabled(database):
    _, reader = database
    with psycopg.connect(reader) as connection:
        connection.execute("SET TRANSACTION READ WRITE")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute("UPDATE erp.parts SET name = 'changed'")


def test_runtime_rejects_owner_connection(database):
    with pytest.raises(ValueError, match="erp_reader"):
        with open_erp(database[0]):
            pass
