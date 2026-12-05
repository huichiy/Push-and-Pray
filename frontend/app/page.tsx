"use client";

import { type FormEvent, Fragment, useEffect, useRef, useState } from "react";
import { backendUrl } from "./backend";
import type { HoldingReply, PriceChoice, PriceChoiceAction, Quotation } from "./quotation";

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
  status: "clarification" | "parked" | "received" | "escalated" | "off_topic" | "declined" | "quoted" | "price_choice";
  message: string;
  status_url: string | null;
  extraction: Extraction | null;
  quotation?: Quotation;
  price_choice?: PriceChoice;
};
type Exchange = { message: string | null; reply: Reply };
const MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024;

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
  const [attachment, setAttachment] = useState<File | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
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
          setAttachment(null);
          if (fileInput.current) fileInput.current.value = "";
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
    const upload = activeToken ? null : attachment;
    const path = activeToken ? `/conversation/${activeToken}/clarify` : upload ? "/conversation/attachment" : "/conversation";
    const contact = { customer_name: company, customer_email: email, browser_key: browserKey() };
    let body: FormData | string;
    if (upload) {
      body = new FormData();
      body.set("customer_name", company);
      body.set("customer_email", email);
      if (contact.browser_key) body.set("browser_key", contact.browser_key);
      body.set("message", submittedMessage);
      body.set("attachment", upload);
    } else {
      body = JSON.stringify(activeToken ? { message: submittedMessage } : { ...contact, message: submittedMessage });
    }
    setSending(true);
    setError("");

    try {
      const response = await fetch(`${backendUrl}${path}`, {
        method: "POST",
        headers: upload ? undefined : { "Content-Type": "application/json" },
        body,
      });
      if (!response.ok) {
        const attachmentError = upload ? (await response.json().catch(() => null))?.detail : null;
        setError(
          typeof attachmentError === "string" ? attachmentError : response.status === 422
            ? (activeToken ? "Enter your reply to the Clarification." : "Check your company name, email, and RFQ.")
            : "The Sales Agent could not read your RFQ. Try again.",
        );
        return;
      }

      const reply: Reply = await response.json();
      const display = upload ? [`Attachment: ${upload.name}`, submittedMessage.trim()].filter(Boolean).join("\n") : submittedMessage;
      setExchanges((previous) => [...previous, { message: display, reply }]);
      const location = statusToken(reply.status_url) ? reply.status_url : window.location.pathname + window.location.search;
      window.history.replaceState(null, "", location);
      setMessage("");
      setAttachment(null);
      if (fileInput.current) fileInput.current.value = "";
    } catch {
      setError("Could not reach the Quotation Agent. Try again.");
    } finally {
      setSending(false);
    }
  }

  async function choosePrice(choice: PriceChoice, action: PriceChoiceAction) {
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
      const outcome: Quotation | HoldingReply = await response.json();
      setExchanges((previous) => previous.map((exchange) => {
        if (exchange.reply.price_choice?.rfq_id !== choice.rfq_id) return exchange;
        const reply: Reply = "status" in outcome ? {
          status: "escalated", message: outcome.message, status_url: outcome.status_path, extraction: null,
        } : {
          status: "quoted", message: "Your Quotation is ready.", status_url: exchange.reply.status_url,
          extraction: exchange.reply.extraction, quotation: outcome,
        };
        return { ...exchange, reply };
      }));
    } catch {
      setError("Could not reach the Quotation Agent. Try again.");
    } finally {
      setSending(false);
    }
  }

  return (
    <>
      <h1>Request a Quotation</h1>
      <p>Welcome. Share your company name and email, then describe the part you need or upload a drawing.</p>

      <section aria-label="RFQ conversation" aria-live="polite">
        {loadingStatus && <p>Loading your RFQ…</p>}
        {exchanges.map(({ message, reply }, index) => (
          <div className="exchange" key={index}>
            {message && <p className="message"><strong>You</strong><br />{message}</p>}
            {reply.extraction && <ExtractionCard extraction={reply.extraction} />}
            <p className="message">{reply.message}</p>
            {reply.quotation && <QuotationCard quotation={reply.quotation} />}
            {reply.price_choice && (
              <PriceChoices choice={reply.price_choice} sending={sending} onChoose={choosePrice} />
            )}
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
          {activeToken ? "Your Clarification reply" : attachment ? "RFQ note (optional)" : "RFQ message"}
          <textarea
            required={Boolean(activeToken) || !attachment}
            rows={4}
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            disabled={sending || loadingStatus}
          />
        </label>
        {!activeToken && <label>
          Drawing photo or PDF
          <input
            ref={fileInput}
            type="file"
            accept=".jpg,.jpeg,.png,.webp,.pdf,image/jpeg,image/png,image/webp,application/pdf"
            aria-describedby="attachment-formats"
            disabled={sending || loadingStatus}
            onChange={(event) => {
              const selected = event.currentTarget.files?.[0] ?? null;
              if (selected && (selected.size === 0 || selected.size > MAX_ATTACHMENT_BYTES)) {
                event.currentTarget.value = "";
                setAttachment(null);
                setError(selected.size === 0 ? "Choose a file that isn’t empty." : "Choose a file no larger than 10 MB.");
                return;
              }
              setAttachment(selected);
              setError("");
            }}
          />
          <small id="attachment-formats">JPEG, PNG, WebP, or PDF, up to 10 MB.</small>
        </label>}
        {error && <p role="alert">{error}</p>}
        <button disabled={sending || loadingStatus || (!message.trim() && !attachment)}>
          {sending ? "Sending…" : activeToken ? "Send reply" : "Send RFQ"}
        </button>
      </form>
    </>
  );
}

function PriceChoices({ choice, sending, onChoose }: {
  choice: PriceChoice;
  sending: boolean;
  onChoose: (choice: PriceChoice, action: PriceChoiceAction) => void;
}) {
  return (
    <div>
      {choice.actions.map((action) => (
        <Fragment key={action}>
          {action === "accept" && <QuotationCard quotation={choice.proposed_quotation} proposed />}
          <button disabled={sending} onClick={() => onChoose(choice, action)}>
            {action === "standard" ? "Choose standard lead time" : action === "decline"
              ? "Decline and request review" : choice.standard_lead_time ? "Accept rush delivery" : "Accept revised price"}
          </button>{" "}
        </Fragment>
      ))}
    </div>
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
