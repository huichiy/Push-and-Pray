import type { PriceChoice, Quotation } from "../quotation";

// Mirrors the backend ConversationReply.
export type ExtractedField<T> = { value: T | null; confidence: number };

export type ExtractedLine = {
  description: string | null;
  description_confidence: number;
  extracted: {
    material: ExtractedField<string>;
    thickness_mm: ExtractedField<number>;
    quantity: ExtractedField<number>;
    requested_delivery_date: ExtractedField<string>;
  };
};

export type Extraction = { line_items: ExtractedLine[] };

export type Reply = {
  status: "clarification" | "parked" | "received" | "escalated" | "off_topic" | "declined" | "quoted" | "price_choice";
  message: string;
  status_url: string | null;
  extraction: Extraction | null;
  quotation?: Quotation;
  price_choice?: PriceChoice;
};

export type Exchange = { id: number; at: string; message: string | null; reply: Reply };
