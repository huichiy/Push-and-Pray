"""Shared RFQ contracts. Money is Decimal in RM and serialized as JSON strings."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field, StringConstraints, computed_field

Confidence = Annotated[float, Field(ge=0, le=1)]
Money = Annotated[Decimal, Field(ge=0)]
NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
NonNegativeInt = Annotated[int, Field(ge=0)]
Quantity = Annotated[int, Field(gt=0)]
Thickness = Annotated[float, Field(gt=0, allow_inf_nan=False)]
PriceSource = Literal["reference_quote", "cost_plus"]
PolicyRuleId = Literal["PR-01", "PR-02", "PR-03", "PR-04", "PR-05", "PR-06", "PR-07", "PR-08"]


class Customer(BaseModel):
    name: NonBlank
    email: EmailStr


class RFQRequest(BaseModel):
    customer_name: NonBlank
    customer_email: EmailStr
    message: Annotated[str, StringConstraints(pattern=r"\S")]


class PartMatch(BaseModel):
    erp_part_id: str
    name: str
    similarity_score: Confidence


class ExtractedField[T](BaseModel):
    value: T | None = None
    confidence: Confidence = 0


class ExtractedFields(BaseModel):
    material: ExtractedField[NonBlank] = Field(default_factory=ExtractedField[NonBlank])
    thickness_mm: ExtractedField[Thickness] = Field(default_factory=ExtractedField[Thickness])
    quantity: ExtractedField[Quantity] = Field(default_factory=ExtractedField[Quantity])
    requested_delivery_date: ExtractedField[date] = Field(default_factory=ExtractedField[date])


class ERPRowReference(BaseModel):
    table: str
    record_id: str


class CostBreakdownLine(BaseModel):
    """Cost for the RFQ line quantity. Historical prices use the same unit as unit_cost."""

    kind: Literal["material", "processing", "bought_out_item"]
    quantity: Annotated[Decimal, Field(gt=0)]
    unit_cost: Money
    subtotal: Money
    erp_row: ERPRowReference
    bom_erp_row: ERPRowReference | None = None
    price_history_erp_rows: list[ERPRowReference] = Field(default_factory=list)
    name: NonBlank | None = None
    current_price: Money | None = None
    average_price_90d: Money | None = None


class PastQuote(BaseModel):
    quote_id: str
    erp_part_id: str
    quantity: Quantity
    unit_price: Money
    quoted_on: date
    unit_cost: Money | None = None

    @computed_field
    @property
    def erp_row(self) -> ERPRowReference:
        return ERPRowReference(table="erp.past_quotes", record_id=self.quote_id)


class ReferenceQuote(PastQuote):
    """The most recent past quote for the part within the comparable quantity range."""


class DraftQuoteLineItem(BaseModel):
    description: str
    extracted: ExtractedFields
    part_match: PartMatch | None = None
    part_erp_row: ERPRowReference | None = None
    cost_breakdown: list[CostBreakdownLine] = Field(default_factory=list)
    standard_lead_time_days: NonNegativeInt | None = None
    stock_on_hand: NonNegativeInt | None = None
    unit_price: Money | None = None
    line_total: Money | None = None
    reference_quote: ReferenceQuote | None = None
    most_recent_past_quote: PastQuote | None = None
    other_past_quotes: list[PastQuote] = Field(default_factory=list)
    price_source: PriceSource | None = None


class DraftQuote(BaseModel):
    """An RFQ with its ERP evidence, including any items the Cost Agent could not price."""

    rfq_id: str
    customer: Customer
    line_items: list[DraftQuoteLineItem] = Field(min_length=1)
    total_cost: Money | None = None
    total_price: Money | None = None
    currency: Literal["RM"] = "RM"
    rfq_date: date
    raw_rfq_text: str
    detected_instructions: list[str] = Field(default_factory=list)

    @computed_field
    @property
    def margin(self) -> Decimal | None:
        """Gross margin as a fraction, undefined until there is a cost and nonzero price."""
        if self.total_cost is None or not self.total_price:
            return None
        return (self.total_price - self.total_cost) / self.total_price


class QuotationLineItem(BaseModel):
    part_name: str
    quantity: Quantity
    unit_price: Money
    line_total: Money


class Quotation(BaseModel):
    rfq_id: str
    customer: Customer
    line_items: list[QuotationLineItem] = Field(min_length=1)
    total_price: Money
    currency: Literal["RM"] = "RM"
    is_demo: bool = False

    @classmethod
    def from_draft_quote(cls, draft_quote: DraftQuote, *, is_demo: bool = False) -> "Quotation":
        if draft_quote.total_price is None:
            raise ValueError("A Quotation requires a total price")

        line_items = []
        for line in draft_quote.line_items:
            quantity = line.extracted.quantity.value
            if (
                line.part_match is None
                or quantity is None
                or line.unit_price is None
                or line.line_total is None
            ):
                raise ValueError("A Quotation requires a matched part, quantity, and prices for each line")
            line_items.append(
                QuotationLineItem(
                    part_name=line.part_match.name,
                    quantity=quantity,
                    unit_price=line.unit_price,
                    line_total=line.line_total,
                )
            )

        return cls(
            rfq_id=draft_quote.rfq_id,
            customer=draft_quote.customer,
            line_items=line_items,
            total_price=draft_quote.total_price,
            currency=draft_quote.currency,
            is_demo=is_demo,
        )


class PolicyCheckResult(BaseModel):
    rule_id: PolicyRuleId
    name: str
    passed: bool
    reason: Annotated[str, StringConstraints(pattern=r"^[^\r\n]+$")]
    checked_by: Literal["code", "core_agent"]


class FixAttempt(BaseModel):
    description: str
    outcome: str


class Escalation(BaseModel):
    rfq_id: str
    draft_quote: DraftQuote
    failed_rules: list[PolicyCheckResult] = Field(min_length=1)
    passed_rules: list[PolicyCheckResult] = Field(default_factory=list)
    fix_attempts: list[FixAttempt] = Field(default_factory=list)
    created_at: datetime
    status: Literal["pending", "approved", "rejected"] = "pending"
