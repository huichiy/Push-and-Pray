"""Customer-safe responses shared by the quotation and conversation routes."""

from typing import Literal

from agents import Model
from pydantic import BaseModel, ConfigDict

from app.contracts import Quotation

type PriceChoiceAction = Literal["accept", "decline", "standard"]

PRICE_CHOICE_ACTIONS: tuple[PriceChoiceAction, ...] = ("accept", "decline")
PRICE_CHOICE_MESSAGE = (
    "We can offer the following revised price. Would you like to accept it or ask our team to review your request?"
)
PREFERRED_PRICE_CHOICE_MESSAGES: dict[PriceChoiceAction, str] = {
    "accept": "Last time you chose the revised price. Would you like to accept the revised price for this RFQ?",
    "decline": "Last time you asked our team to review your RFQ. Would you like a team review again?",
}


class HoldingReply(BaseModel):
    rfq_id: str
    status: Literal["escalated"] = "escalated"
    message: str = "We received your request. Our team will review it and get back to you."
    status_path: str


class PriceChoice(BaseModel):
    rfq_id: str
    status: Literal["price_choice"] = "price_choice"
    message: str = PRICE_CHOICE_MESSAGE
    proposed_quotation: Quotation
    decision_path: str
    actions: tuple[PriceChoiceAction, ...] = PRICE_CHOICE_ACTIONS
    standard_lead_time: bool = False

    @classmethod
    def for_quotation(
        cls, quotation: Quotation, token: str, preferred_action: PriceChoiceAction | None,
    ) -> "PriceChoice":
        actions = PRICE_CHOICE_ACTIONS
        message = PRICE_CHOICE_MESSAGE
        if preferred_action is not None:
            actions = tuple(sorted(actions, key=lambda action: action != preferred_action))
            message = PREFERRED_PRICE_CHOICE_MESSAGES[preferred_action]
        return cls(
            rfq_id=quotation.rfq_id, proposed_quotation=quotation, decision_path=f"/rfq/price-choices/{token}",
            message=message, actions=actions,
        )


class PriceChoiceDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: PriceChoiceAction


def get_core_model() -> Model | None:
    """Use the configured model unless the caller injects a test model."""
    return None
