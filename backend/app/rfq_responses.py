"""Customer-safe responses shared by the quotation and conversation routes."""

from typing import Literal

from agents import Model
from pydantic import BaseModel, ConfigDict

from app.contracts import Quotation


class HoldingReply(BaseModel):
    rfq_id: str
    status: Literal["escalated", "parked"] = "escalated"
    message: str = "We received your request. Our team will review it and get back to you."
    status_path: str


class PriceChoice(BaseModel):
    rfq_id: str
    status: Literal["price_choice"] = "price_choice"
    message: str = "We can offer the following revised price. Would you like to accept it or ask our team to review your request?"
    proposed_quotation: Quotation
    decision_path: str


class PriceChoiceDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["accept", "decline"]


def get_core_model() -> Model | None:
    """Use the configured model unless the caller injects a test model."""
    return None
