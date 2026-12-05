"use client";

import { type FormEvent, useState } from "react";
import { backendUrl } from "./backend";

type ExtractedField<T> = { value: T | null; confidence: number };

type ExtractedLine = {
  description: string | null;
  description_confidence: number;
  extracted: {
    material: ExtractedField<string>;
    thickness_mm: ExtractedField<number>;
    quantity: ExtractedField<number>;
    requested_delivery_date: ExtractedField<string>;
  };
};

type Extraction = { line_items: ExtractedLine[] };
type Exchange = { message: string; extraction: Extraction };

export default function Home() {
  const [message, setMessage] = useState("");
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  async function sendRfq(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const submittedMessage = message;
    setSending(true);
    setError("");

    try {
      const response = await fetch(`${backendUrl}/rfq/extract`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          customer_name: form.get("customer_name"),
          customer_email: form.get("customer_email"),
          message: submittedMessage,
        }),
      });
      if (!response.ok) {
        setError(
          response.status === 422
            ? "Check your name, email, and RFQ."
            : "The Sales Agent could not read your RFQ. Try again.",
        );
        return;
      }

      const extraction: Extraction = await response.json();
      setExchanges((previous) => [...previous, { message: submittedMessage, extraction }]);
      setMessage("");
    } catch {
      setError("Could not reach the Quotation Agent. Try again.");
    } finally {
      setSending(false);
    }
  }

  return (
    <>
      <h1>Request a Quotation</h1>
      <p>Describe the parts you need, including material, thickness, quantity, and delivery date.</p>

      <section aria-label="RFQ conversation" aria-live="polite">
        {exchanges.map(({ message, extraction }, index) => (
          <div className="exchange" key={index}>
            <p className="message">
              <strong>You</strong><br />{message}
            </p>
            <ExtractionCard extraction={extraction} />
          </div>
        ))}
      </section>

      <form onSubmit={sendRfq}>
        <div className="contact">
          <label>
            Name or company
            <input name="customer_name" autoComplete="organization" required />
          </label>
          <label>
            Email
            <input name="customer_email" type="email" autoComplete="email" required />
          </label>
        </div>
        <label>
          RFQ message
          <textarea
            required
            rows={4}
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            disabled={sending}
          />
        </label>
        {error && <p role="alert">{error}</p>}
        <button disabled={sending || !message.trim()}>{sending ? "Sending…" : "Send RFQ"}</button>
      </form>
    </>
  );
}

function ExtractionCard({ extraction }: { extraction: Extraction }) {
  return (
    <article className="quotation">
      <h2>What the Sales Agent understood</h2>
      {extraction.line_items.map(({ description, description_confidence, extracted }, index) => (
        <dl className="extracted-fields" key={index}>
          <Field label="Part description" field={{ value: description, confidence: description_confidence }} />
          <Field label="Material" field={extracted.material} />
          <Field label="Thickness" field={extracted.thickness_mm} unit=" mm" />
          <Field label="Quantity" field={extracted.quantity} />
          <Field label="Requested delivery date" field={extracted.requested_delivery_date} />
        </dl>
      ))}
    </article>
  );
}

function Field({
  label,
  field,
  unit = "",
}: {
  label: string;
  field: ExtractedField<string | number>;
  unit?: string;
}) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>
        {field.value === null ? "Unconfirmed" : <>{field.value}{unit}</>}
        <small>{Math.round(field.confidence * 100)}% confidence</small>
      </dd>
    </div>
  );
}
