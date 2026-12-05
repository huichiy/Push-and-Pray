import type { CSSProperties } from "react";
import type { PriceChoice, PriceChoiceAction, Quotation } from "../quotation";
import type { ExtractedField, Extraction } from "./types";

// Fields below this confidence are unconfirmed for the Clarification (README, issue #9).
const CONFIRMED = 0.75;

export function QuotationCard({ quotation, proposed = false }: { quotation: Quotation; proposed?: boolean }) {
  return (
    <article className="card quote-card">
      <header className="card-head">
        <h3>{proposed ? "Revised price" : quotation.is_demo ? "Demo Quotation" : "Quotation"}</h3>
        <code className="code">{quotation.rfq_id}</code>
      </header>
      {quotation.is_demo && <p className="card-note">Sample prices for a fixture RFQ.</p>}
      <ul className="quote-lines">
        {quotation.line_items.map((item, index) => (
          <li key={index} style={{ "--i": index } as CSSProperties}>
            <span className="line-label">
              {item.quantity} × {item.part_name}
              <small>{quotation.currency} {item.unit_price} each</small>
            </span>
            <span className="num">{quotation.currency} {item.line_total}</span>
          </li>
        ))}
        <li className="quote-total" style={{ "--i": quotation.line_items.length } as CSSProperties}>
          <span>Total</span>
          <span className="num">{quotation.currency} {quotation.total_price}</span>
        </li>
      </ul>
      {!proposed && <p className="checked"><Enso /> Checked against our pricing rules</p>}
    </article>
  );
}

export function PriceChoiceCard({ choice, busy, onChoose }: {
  choice: PriceChoice;
  busy: boolean;
  onChoose: (choice: PriceChoice, action: PriceChoiceAction) => void;
}) {
  const labels: Record<PriceChoiceAction, string> = {
    accept: choice.standard_lead_time ? "Accept rush delivery" : "Accept revised price",
    standard: "Choose standard lead time",
    decline: "Decline and request review",
  };
  return (
    <div className="choice">
      <QuotationCard quotation={choice.proposed_quotation} proposed />
      <div className="choice-actions">
        {(choice.actions ?? ["accept", "decline"]).map((action, index) => (
          <button key={action} type="button" className={index === 0 ? "btn btn-primary" : "btn btn-outline"}
            disabled={busy} onClick={() => onChoose(choice, action)}>
            {labels[action]}
          </button>
        ))}
      </div>
    </div>
  );
}

export function EscalationCard({ statusUrl }: { statusUrl: string | null }) {
  return (
    <article className="card escalation-card">
      <span className="breathing-dot" aria-hidden="true" />
      <div className="escalation-text">
        <h3>Being checked by our team</h3>
        <p>Your Quotation follows once it is checked.</p>
      </div>
      {statusUrl && <a className="btn btn-outline" href={statusUrl}>Track status</a>}
    </article>
  );
}

export function FieldsCard({ extraction, asking }: { extraction: Extraction; asking: boolean }) {
  return (
    <article className="card fields-card">
      <header className="card-head">
        <h3>{asking ? "Details still to confirm" : "What the Sales Agent understood"}</h3>
      </header>
      {extraction.line_items.map(({ description, description_confidence, extracted }, index) => (
        <dl className="fields" key={index}>
          <Field label="Part" field={{ value: description, confidence: description_confidence }} />
          <Field label="Material" field={extracted.material} />
          <Field label="Thickness" field={extracted.thickness_mm} unit=" mm" />
          <Field label="Quantity" field={extracted.quantity} />
          <Field label="Needed by" field={extracted.requested_delivery_date} />
        </dl>
      ))}
    </article>
  );
}

function Field({ label, field, unit = "" }: { label: string; field: ExtractedField<string | number>; unit?: string }) {
  const unconfirmed = field.value === null || field.confidence < CONFIRMED;
  return (
    <div className={unconfirmed ? "field field-open" : "field"}>
      <dt>{label}</dt>
      <dd>
        {field.value === null ? "Unconfirmed" : <>{field.value}{unit}</>}
        <small>{Math.round(field.confidence * 100)}% sure</small>
      </dd>
    </div>
  );
}

export function Enso() {
  return (
    <svg className="enso" viewBox="0 0 24 24" aria-hidden="true">
      <path className="enso-ring" d="M12 3.2a8.8 8.8 0 1 1-7.6 4.4" />
      <path className="enso-check" d="M8.2 12.4l2.6 2.6 5-5.4" />
    </svg>
  );
}
