// Mirrors the backend Quotation. Decimal RM amounts arrive as strings.
export type Quotation = {
  rfq_id: string;
  customer: { name: string; email: string };
  line_items: {
    part_name: string;
    quantity: number;
    unit_price: string;
    line_total: string;
  }[];
  total_price: string;
  currency: "RM";
  is_demo: boolean;
};

export type HoldingReply = {
  rfq_id: string;
  status: "escalated";
  message: string;
  status_path: string;
};

export type PriceChoiceAction = "accept" | "decline" | "standard";

export type PriceChoice = {
  rfq_id: string;
  status: "price_choice";
  message: string;
  proposed_quotation: Quotation;
  decision_path: string;
  actions: PriceChoiceAction[];
  standard_lead_time: boolean;
};
