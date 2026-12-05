"use client";

import { type FormEvent, useState } from "react";
import { backendUrl } from "./backend";
import type { HoldingReply, PriceChoice, Quotation } from "./quotation";

type Exchange = { message: string; reply: Quotation | HoldingReply | PriceChoice };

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
      const response = await fetch(`${backendUrl}/rfq`, {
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
            : "The RFQ could not be sent. Try again.",
        );
        return;
      }

      const reply: Exchange["reply"] = await response.json();
      setExchanges((previous) => [...previous, { message: submittedMessage, reply }]);
      setMessage("");
    } catch {
      setError("Could not reach the Quotation Agent. Try again.");
    } finally {
      setSending(false);
    }
  }

  async function choosePrice(choice: PriceChoice, action: "accept" | "decline") {
    setSending(true);
    setError("");
    try {
      const response = await fetch(`${backendUrl}${choice.decision_path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action }),
      });
      if (!response.ok) {
        setError(response.status === 409 ? "This price choice has already been answered." : "Your choice could not be completed. Please try again.");
        return;
      }
      const reply: Quotation | HoldingReply = await response.json();
      setExchanges((previous) => previous.map((exchange) => exchange.reply.rfq_id === choice.rfq_id ? { ...exchange, reply } : exchange));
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
        {exchanges.map(({ message, reply }) => (
          <div className="exchange" key={reply.rfq_id}>
            <p className="message">
              <strong>You</strong><br />{message}
            </p>
            {"status" in reply ? reply.status === "price_choice" ? (
              <div>
                <p>{reply.message}</p>
                <QuotationCard quotation={reply.proposed_quotation} proposed />
                <button disabled={sending} onClick={() => choosePrice(reply, "accept")}>Accept revised price</button>{" "}
                <button disabled={sending} onClick={() => choosePrice(reply, "decline")}>Decline and request review</button>
              </div>
            ) : <p>{reply.message} <a href={reply.status_path}>Check RFQ status</a></p> : <QuotationCard quotation={reply} />}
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

function QuotationCard({ quotation, proposed = false }: { quotation: Quotation; proposed?: boolean }) {
  return (
    <article className="quotation">
      <h2>{proposed ? "Proposed revised price" : quotation.is_demo ? "Demo Quotation" : "Quotation"}</h2>
      {quotation.is_demo && <p>Sample prices for a fixture RFQ.</p>}
      <ul>
        {quotation.line_items.map((item, index) => (
          <li key={index}>
            {item.quantity} × {item.part_name} at {quotation.currency} {item.unit_price} each
            <br />
            {quotation.currency} {item.line_total}
          </li>
        ))}
      </ul>
      <strong>Total {quotation.currency} {quotation.total_price}</strong>
    </article>
  );
}
