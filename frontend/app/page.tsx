"use client";

import { type FormEvent, useEffect, useState } from "react";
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
type Reply = {
  status: "clarification" | "parked" | "received" | "escalated" | "off_topic" | "declined";
  message: string;
  status_url: string | null;
  extraction: Extraction | null;
};
type Exchange = { message: string | null; reply: Reply };

function statusToken(url: string | null | undefined) {
  return url?.match(/#rfq=([A-Za-z0-9_-]{43})$/)?.[1];
}

function browserKey() {
  try {
    const stored = localStorage.getItem("push-and-pray-rfq-browser");
    if (stored && /^[0-9a-f]{64}$/.test(stored)) return stored;
    const random = crypto.getRandomValues(new Uint8Array(32));
    const key = Array.from(random, (byte) => byte.toString(16).padStart(2, "0")).join("");
    localStorage.setItem("push-and-pray-rfq-browser", key);
    return key;
  } catch {
    return null;
  }
}

export default function Home() {
  const [company, setCompany] = useState("");
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState("");
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [sending, setSending] = useState(false);
  const [loadingStatus, setLoadingStatus] = useState(false);
  const [error, setError] = useState("");
  const latest = exchanges.at(-1)?.reply;
  const waitingForAnswer = latest?.status === "clarification" || latest?.status === "parked";
  const activeToken = waitingForAnswer ? statusToken(latest.status_url) : undefined;

  useEffect(() => {
    let request: AbortController | undefined;

    async function loadStatus() {
      request?.abort();
      const token = statusToken(window.location.hash);
      if (!token) {
        setLoadingStatus(false);
        return;
      }
      const current = new AbortController();
      request = current;
      setLoadingStatus(true);
      setError("");
      try {
        const response = await fetch(`${backendUrl}/conversation/${token}`, { signal: current.signal });
        if (!response.ok) throw new Error("RFQ status unavailable");
        const reply: Reply = await response.json();
        if (!current.signal.aborted) {
          setExchanges([{ message: null, reply }]);
          setMessage("");
        }
      } catch {
        if (!current.signal.aborted) setError("This RFQ status link could not be opened.");
      } finally {
        if (!current.signal.aborted) setLoadingStatus(false);
      }
    }

    void loadStatus();
    window.addEventListener("hashchange", loadStatus);
    return () => {
      request?.abort();
      window.removeEventListener("hashchange", loadStatus);
    };
  }, []);

  useEffect(() => {
    if (!activeToken) return;
    function parkOnLeave() {
      navigator.sendBeacon(`${backendUrl}/conversation/${activeToken}/park`);
    }
    window.addEventListener("pagehide", parkOnLeave);
    return () => window.removeEventListener("pagehide", parkOnLeave);
  }, [activeToken]);

  async function sendRfq(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const submittedMessage = message;
    const path = activeToken ? `/conversation/${activeToken}/clarify` : "/conversation";
    setSending(true);
    setError("");

    try {
      const response = await fetch(`${backendUrl}${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(activeToken ? { message: submittedMessage } : {
          customer_name: company, customer_email: email, message: submittedMessage, browser_key: browserKey(),
        }),
      });
      if (!response.ok) {
        setError(
          response.status === 422
            ? (activeToken ? "Enter your reply to the Clarification." : "Check your company name, email, and RFQ.")
            : "The Sales Agent could not read your RFQ. Try again.",
        );
        return;
      }

      const reply: Reply = await response.json();
      setExchanges((previous) => [...previous, { message: submittedMessage, reply }]);
      window.history.replaceState(null, "", reply.status_url ?? (window.location.pathname + window.location.search));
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
      <p>Welcome. Please share your company name and email, then describe the part you need.</p>

      <section aria-label="RFQ conversation" aria-live="polite">
        {loadingStatus && <p>Loading your RFQ…</p>}
        {exchanges.map(({ message, reply }, index) => (
          <div className="exchange" key={index}>
            {message && <p className="message"><strong>You</strong><br />{message}</p>}
            {reply.extraction && <ExtractionCard extraction={reply.extraction} />}
            <p className="message">{reply.message}</p>
            {reply.status_url && <p><a href={reply.status_url}>RFQ status link</a></p>}
          </div>
        ))}
      </section>

      <form onSubmit={sendRfq}>
        {!activeToken && <div className="contact">
          <label>
            Company name
            <input autoComplete="organization" value={company} onChange={(event) => setCompany(event.target.value)} required />
          </label>
          <label>
            Email
            <input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} required />
          </label>
        </div>}
        <label>
          {activeToken ? "Your Clarification reply" : "RFQ message"}
          <textarea
            required
            rows={4}
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            disabled={sending || loadingStatus}
          />
        </label>
        {error && <p role="alert">{error}</p>}
        <button disabled={sending || loadingStatus || !message.trim()}>
          {sending ? "Sending…" : activeToken ? "Send reply" : "Send RFQ"}
        </button>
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
