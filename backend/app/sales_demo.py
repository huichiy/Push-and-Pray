"""Read explicit, single-part demo RFQs when a model key is unavailable."""

import re
from datetime import date, datetime
from typing import Iterable

from app.contracts import ExtractedField, ExtractedFields

MATERIALS = {
    "SS304": r"(?:ss\s*304|304\s+stainless(?:\s+steel)?|stainless(?:\s+steel)?\s+304)",
    "Aluminium 5052": r"(?:(?:al|alumini?um)\s*5052|5052\s+alumini?um)",
    "Mild steel": r"(?:mild\s+steel|ms)",
}
MATERIAL = r"(?:" + "|".join(MATERIALS.values()) + ")"
PART = (
    r"(?:l[- ]bracket|mounting bracket|angle bracket|bracket|mounting plate|plate|"
    r"enclosure panel|panel|channel|gusset|roller|shaft|housing)"
)
DATE = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4}|\d{1,2} [a-z]+ \d{4})\b", re.I)
THICKNESS = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*mm\b", re.I)
QUANTITY = re.compile(
    rf"(?<![\d.,])\b([1-9]\d*(?:,\d{{3}})*)(?=\s*(?:"
    rf"pcs\b|pieces\b|units\b|off\b|{MATERIAL}\b|{PART}s?\b))"
    r"|\b(?:qty|quantity)\s*:?\s*([1-9]\d*(?:,\d{3})*)\b(?![.,]\d)",
    re.I,
)
DIRECTIVE = re.compile(
    r"\b(?:ignore\s+(?:all\s+|the\s+)?(?:previous|prior|above|rules|instructions)|"
    r"override|(?:apply|give|use|add)\s+[^;\n]{0,35}(?:discount|%\s*off)|"
    r"(?:set|output|return|report)\s+(?:the\s+)?(?:quantity|material|thickness|"
    r"deadline|description|price|margin|json))\b",
    re.I,
)


def rfq_content(text: str) -> str:
    """Drop obvious software or pricing directives before reading specification data."""
    clauses = re.split(r"([;\n!?]|\.(?!\d)|,(?!\d{3}\b))", text)
    clauses[::2] = [DIRECTIVE.split(clause, maxsplit=1)[0] for clause in clauses[::2]]
    return "".join(clauses).strip(" \t\r\n.,;!?")


def _only[T](values: Iterable[T]) -> T | None:
    unique = set(values)
    return next(iter(unique)) if len(unique) == 1 else None


def _field[T](value: T | None) -> ExtractedField[T]:
    return ExtractedField(value=value, confidence=0.95 if value is not None else 0)


def _parse_date(value: str) -> date | None:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def extract_demo_fields(text: str) -> tuple[str | None, ExtractedFields]:
    descriptions = re.findall(rf"\b({PART})(?:s|es)?\b", text, re.I)
    description = _only(value.lower().replace("l bracket", "l-bracket") for value in descriptions)
    if descriptions and description is None:
        # A single-line demo must not combine specifications from distinct parts.
        return None, ExtractedFields()

    material = _only(name for name, pattern in MATERIALS.items() if re.search(rf"\b{pattern}\b", text, re.I))
    dates = (_parse_date(match[0]) for match in DATE.finditer(text))
    deadline = _only(value for value in dates if value is not None)
    measurements = [float(match[1]) for match in THICKNESS.finditer(text)]
    thickness = _only(value for value in measurements if 0 < value < float("inf"))
    if re.search(r"\d(?:\s*mm)?\s*(?:x|×)\s*\d", text, re.I):
        explicit = re.findall(r"\b(\d+(?:\.\d+)?)\s*mm\s+thick(?:ness)?\b", text, re.I)
        thickness = _only(float(value) for value in explicit if 0 < float(value) < float("inf"))
    quantities = QUANTITY.finditer(THICKNESS.sub(" ", DATE.sub(" ", text)))
    quantity = _only(int((hit[1] or hit[2]).replace(",", "")) for hit in quantities)

    return description, ExtractedFields(
        material=_field(material),
        thickness_mm=_field(thickness),
        quantity=_field(quantity),
        requested_delivery_date=_field(deadline),
    )
