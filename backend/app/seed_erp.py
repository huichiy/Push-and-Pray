"""Run `python -m app.seed_erp --as-of 2026-12-05` using ERP_ADMIN_DATABASE_URL."""

import argparse
import os
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import psycopg
from dotenv import load_dotenv

from app.erp import embed_description, vector_literal


def seed(connection, on: date):
    """Idempotent insert-only seed. Existing scenario changes are never reset."""
    for i in range(1, 11):
        connection.execute("INSERT INTO erp.customers VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                           (f"CUS-{i:03}", "Demo Fabrication" if i == 1 else f"Customer {i}",
                            "quotes@example.com" if i == 1 else f"quotes{i}@example.com"))
    components = [
        ("SS304", "SS304 sheet / kg", "material", "12"),
        ("AL5052", "Aluminium 5052 sheet / kg", "material", "10"),
        ("MS", "Mild steel / kg", "material", "5"),
        ("LAB", "Cutting and forming / hour", "processing", "30"),
        ("FASTENER", "Fastener / piece", "bought_out_item", "0.50"),
        ("SKF6204", "SKF 6204-2RS1 / piece", "bought_out_item", "18"),
    ]
    for component, name, kind, price in components:
        connection.execute("INSERT INTO erp.components VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                           (component, name, kind))
        for offset in range(90, -1, -1):
            day = on - timedelta(days=offset)
            current = Decimal(price) * (Decimal("1.15") if component == "AL5052" and offset == 0 else 1)
            connection.execute("INSERT INTO erp.component_prices VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                               (f"{component}-{day}", component, day, current))
    shapes = ["L-bracket", "mounting plate", "enclosure panel", "channel", "gusset",
              "conveyor side plate", "conveyor roller support", "conveyor bearing housing",
              "conveyor guide", "conveyor motor mount"]
    materials = [("SS304", "SS304"), ("Aluminium 5052", "AL5052"), ("Mild steel", "MS")]
    for i in range(30):
        part = f"PART-{i + 1:03}"
        material, component = materials[i // 10]
        name = f"{material} {shapes[i % 10]}"
        connection.execute("INSERT INTO erp.parts VALUES (%s,%s,%s,%s,%s,%s::vector) ON CONFLICT DO NOTHING",
                           (part, name, material, 2, 7 + i % 5, vector_literal(embed_description(name))))
        bom = [(component, Decimal("0.35")), ("LAB", Decimal("0.06")), ("FASTENER", Decimal(1))]
        if i % 10 == 7:
            bom.append(("SKF6204", Decimal(1)))
        for j, (component_id, amount) in enumerate(bom):
            connection.execute("INSERT INTO erp.bom VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                               (f"BOM-{i + 1:03}-{j}", part, component_id, amount))
    for i in range(99):
        # Synthetic historical costs agree with BOM quantities before the AL spike.
        part_index = i % 30
        material_cost = [Decimal("12"), Decimal("10"), Decimal("5")][part_index // 10]
        cost = material_cost * Decimal("0.35") + Decimal("2.30")
        if part_index % 10 == 7:
            cost += 18
        connection.execute("INSERT INTO erp.past_quotes VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                           (f"QUOTE-{i + 1:03}", f"CUS-{i % 10 + 1:03}", f"PART-{part_index + 1:03}",
                            [100, 250, 500][i % 3], (cost / Decimal("0.75")).quantize(Decimal("0.01")),
                            cost, on - timedelta(days=2 + i % 88)))
    connection.execute("INSERT INTO erp.past_quotes VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                       ("QUOTE-DEMO", "CUS-001", "PART-001", 100, Decimal("8.50"), Decimal("6.50"), on - timedelta(days=1)))


def main():
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date(2026, 12, 5))
    args = parser.parse_args()
    with psycopg.connect(os.environ["ERP_ADMIN_DATABASE_URL"]) as connection:
        connection.execute((Path(__file__).resolve().parents[1] / "sql/001_erp.sql").read_text())
        seed(connection, args.as_of)
    print(f"Mock ERP seeded as of {args.as_of}: 10 Customers, 30 parts, 100 past quotes.")


if __name__ == "__main__":
    main()
