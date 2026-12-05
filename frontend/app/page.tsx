"use client";

import { ArrowDown, ArrowRight, ArrowUp, MessageSquare, Paperclip, X } from "lucide-react";
import { type ChangeEvent, type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { backendUrl } from "./backend";
import { AvatarStage, StatusPill, type AvatarState, type Gesture } from "./chat/avatar";
import { EscalationCard, FieldsCard, PriceChoiceCard, QuotationCard } from "./chat/cards";
import { Typewriter } from "./chat/typewriter";
import type { Exchange, Reply } from "./chat/types";
import type { HoldingReply, PriceChoice, PriceChoiceAction, Quotation } from "./quotation";
import "./zen.css";

const GREETING = "Hello, I'm the Sales Agent for Tan Metal Works. Tell me the part, quantity and date you need, or attach a drawing.";
const STEPS = ["Reading RFQ", "Matching part", "Pricing from ERP", "Checking 8 Policy Rules"];
const MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024;
const timeFormat = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit" });

type Action =
  | { kind: "restore"; path: string }
  | { kind: "conversation"; path: string; body: FormData | string; display: string; clarify: boolean; at: string }
  | { kind: "choice"; path: string; body: string; exchange: Exchange };

type ChatError = { message: string; retry?: Action };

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

async function requestError(action: Action, response: Response) {
  if (action.kind === "restore") return "This RFQ status link could not be opened.";
  if (action.kind === "choice") {
    return response.status === 409 ? "This price choice has already been answered." : "Your choice could not be completed. Please try again.";
  }
  if (action.body instanceof FormData) {
    const detail = (await response.json().catch(() => null))?.detail;
    if (typeof detail === "string") return detail;
  }
  if (response.status === 422) {
    return action.clarify ? "Enter your reply to the Clarification." : "Check your company name, email, and RFQ.";
  }
  return "The Sales Agent could not read your RFQ. Try again.";
}

function CustomerMessage({ message, at }: { message: string; at: string }) {
  return (
    <div className="customer-message">
      <p className="customer-bubble"><span className="sr-only">You: </span>{message}</p>
      <time className="num" dateTime={at}>{timeFormat.format(new Date(at))}</time>
    </div>
  );
}

function ReplyCards({ reply, busy, onChoose }: {
  reply: Reply;
  busy: boolean;
  onChoose: (choice: PriceChoice, action: PriceChoiceAction) => void;
}) {
  const asking = reply.status === "clarification" || reply.status === "parked";
  return (
    <div className="reply-cards">
      {reply.extraction && <FieldsCard extraction={reply.extraction} asking={asking} />}
      {reply.status === "quoted" && reply.quotation && <QuotationCard quotation={reply.quotation} />}
      {reply.status === "price_choice" && reply.price_choice && (
        <PriceChoiceCard choice={reply.price_choice} busy={busy} onChoose={onChoose} />
      )}
      {reply.status === "escalated"
        ? <EscalationCard statusUrl={reply.status_url} />
        : reply.status_url && <a className="status-link" href={reply.status_url}>RFQ status link</a>}
    </div>
  );
}

export default function Home() {
  const [company, setCompany] = useState("");
  const [email, setEmail] = useState("");
  const [contactReady, setContactReady] = useState(false);
  const [message, setMessage] = useState("");
  const [attachment, setAttachment] = useState<File | null>(null);
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [pending, setPending] = useState<Action | null>(null);
  const [error, setError] = useState<ChatError | null>(null);
  const [typingId, setTypingId] = useState<number | null>(null);
  const [gesture, setGesture] = useState<Gesture>(null);
  const [step, setStep] = useState(0);
  const [hasNewMessage, setHasNewMessage] = useState(false);
  const nextId = useRef(0);
  const request = useRef<AbortController | null>(null);
  const companyInput = useRef<HTMLInputElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  const latest = exchanges.at(-1)?.reply;
  const waitingForAnswer = latest?.status === "clarification" || latest?.status === "parked";
  const activeToken = waitingForAnswer ? statusToken(latest.status_url) : undefined;
  const disabled = Boolean(pending) || (!contactReady && !activeToken);
  const canSend = !disabled && Boolean(message.trim() || (!activeToken && attachment));
  const state: AvatarState = pending ? "thinking" : typingId !== null ? "speaking" : message.trim() ? "listening" : "idle";
  let caption = latest?.message ?? GREETING;
  if (error) caption = error.message;
  else if (pending?.kind === "conversation") caption = STEPS[step] + "…";
  else if (state === "listening") caption = "Listening…";

  const run = useCallback(async (action: Action) => {
    if (request.current) return;
    const current = new AbortController();
    request.current = current;
    setPending(action);
    setStep(0);
    setError(null);
    setTypingId(null);
    if (action.kind !== "restore") setGesture({ name: "nod", id: ++nextId.current });

    try {
      const options: RequestInit = { signal: current.signal };
      if (action.kind !== "restore") {
        options.method = "POST";
        options.body = action.body;
        if (typeof action.body === "string") options.headers = { "Content-Type": "application/json" };
      }
      const response = await fetch(backendUrl + action.path, options);
      if (!response.ok) {
        const message = await requestError(action, response);
        if (!current.signal.aborted) setError({ message, retry: [409, 422].includes(response.status) ? undefined : action });
        return;
      }

      let reply: Reply;
      if (action.kind === "choice") {
        const outcome: Quotation | HoldingReply = await response.json();
        reply = "status" in outcome
          ? { status: outcome.status, message: outcome.message, status_url: outcome.status_path, extraction: null }
          : { ...action.exchange.reply, status: "quoted", message: "Your Quotation is ready.", price_choice: undefined, quotation: outcome };
      } else {
        reply = await response.json();
      }
      if (current.signal.aborted) return;

      const id = ++nextId.current;
      if (action.kind === "choice") {
        setExchanges(previous => previous.map(exchange => exchange.id === action.exchange.id ? { ...exchange, id, reply } : exchange));
      } else {
        const exchange = {
          id, at: action.kind === "restore" ? new Date().toISOString() : action.at,
          message: action.kind === "restore" ? null : action.display, reply,
        };
        setExchanges(previous => action.kind === "restore" ? [exchange] : [...previous, exchange]);
        if (action.kind === "conversation") {
          const location = statusToken(reply.status_url) ? reply.status_url : window.location.pathname + window.location.search;
          window.history.replaceState(null, "", location);
        }
        setMessage("");
        setAttachment(null);
        if (fileInput.current) fileInput.current.value = "";
      }
      setTypingId(id);
      setGesture({ name: reply.status === "escalated" ? "reassure" : "present", id });
    } catch {
      if (!current.signal.aborted) {
        setError({ message: action.kind === "restore" ? "This RFQ status link could not be opened." : "Could not reach the Quotation Agent. Try again.", retry: action });
      }
    } finally {
      if (request.current === current) {
        request.current = null;
        setPending(null);
      }
    }
  }, []);

  useEffect(() => {
    function restore() {
      request.current?.abort();
      request.current = null;
      setPending(null);
      setError(null);
      const token = statusToken(window.location.hash);
      if (token) {
        setExchanges([]);
        void run({ kind: "restore", path: `/conversation/${token}` });
      }
    }
    restore();
    window.addEventListener("hashchange", restore);
    return () => {
      window.removeEventListener("hashchange", restore);
      request.current?.abort();
      request.current = null;
    };
  }, [run]);

  useEffect(() => {
    if (!activeToken) return;
    function parkOnLeave() {
      navigator.sendBeacon(`${backendUrl}/conversation/${activeToken}/park`);
    }
    window.addEventListener("pagehide", parkOnLeave);
    return () => window.removeEventListener("pagehide", parkOnLeave);
  }, [activeToken]);

  useEffect(() => {
    if (pending?.kind !== "conversation" || step === STEPS.length - 1) return;
    const timer = window.setTimeout(() => setStep(step + 1), 1200);
    return () => window.clearTimeout(timer);
  }, [pending, step]);

  useEffect(() => {
    // Keep the greeting at the top until there is a message or request to follow.
    if (!pending && !exchanges.length && !error) return;
    const viewport = log.current;
    if (!viewport || !content.current) return;
    const observer = new ResizeObserver(() => {
      if (atBottom.current) viewport.scrollTop = viewport.scrollHeight;
      else setHasNewMessage(true);
    });
    observer.observe(content.current);
    return () => observer.disconnect();
  }, [pending, exchanges.length, error]);

  function confirmContact(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setCompany(company.trim());
    setEmail(email.trim());
    setContactReady(true);
    requestAnimationFrame(() => composer.current?.focus());
  }

  function selectAttachment(event: ChangeEvent<HTMLInputElement>) {
    const file = event.currentTarget.files?.[0] ?? null;
    if (file && (file.size === 0 || file.size > MAX_ATTACHMENT_BYTES)) {
      event.currentTarget.value = "";
      setAttachment(null);
      setError({ message: file.size === 0 ? "Choose a file that isn’t empty." : "Choose a file no larger than 10 MB." });
      return;
    }
    setAttachment(file);
    setError(null);
  }

  function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSend) return;
    const upload = activeToken ? null : attachment;
    const contact = { customer_name: company.trim(), customer_email: email.trim(), browser_key: browserKey() };
    let body: FormData | string;
    if (upload) {
      body = new FormData();
      body.set("customer_name", contact.customer_name);
      body.set("customer_email", contact.customer_email);
      if (contact.browser_key) body.set("browser_key", contact.browser_key);
      body.set("message", message);
      body.set("attachment", upload);
    } else {
      body = JSON.stringify(activeToken ? { message } : { ...contact, message });
    }
    void run({
      kind: "conversation", body, at: new Date().toISOString(), clarify: Boolean(activeToken),
      path: activeToken ? `/conversation/${activeToken}/clarify` : upload ? "/conversation/attachment" : "/conversation",
      display: upload ? [`Attachment: ${upload.name}`, message.trim()].filter(Boolean).join("\n") : message,
    });
  }

  function choosePrice(exchange: Exchange, choice: PriceChoice, action: PriceChoiceAction) {
    void run({ kind: "choice", path: choice.decision_path, body: JSON.stringify({ action }), exchange });
  }

  return (
    <div className="zen-chat">
      <h1 className="sr-only">Request a Quotation</h1>
      <AvatarStage state={state} gesture={gesture} caption={caption} captionTone={error ? "risk" : "plain"} />
      <section className="chat-card" aria-label="RFQ conversation">
        <header className="chat-head">
          <div className="chat-identity">
            <span className="head-emblem" aria-hidden="true"><MessageSquare /></span>
            <div><h2>Sales Agent</h2><p>Quotations for Tan Metal Works</p></div>
          </div>
          <StatusPill state={state} />
        </header>

        <div className="log-wrap">
          <div className="chat-log" ref={log} tabIndex={0} role="log" aria-label="Conversation history" onScroll={event => {
            const el = event.currentTarget;
            atBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
            if (atBottom.current) setHasNewMessage(false);
          }}>
            <div className="log-content" ref={content}>
              <div className="today">Today</div>
              <div className="agent-message">
                <p className="agent-label">Sales Agent</p>
                <p className="agent-bubble">{GREETING}</p>
              </div>

              {!activeToken && pending?.kind !== "restore" && (contactReady ? (
                <div className="contact-summary">
                  <span>Quoting for <strong>{company}</strong> · {email}</span>
                  <button type="button" disabled={Boolean(pending)} onClick={() => {
                    setContactReady(false);
                    requestAnimationFrame(() => companyInput.current?.focus());
                  }}>Change</button>
                </div>
              ) : (
                <form className="contact-card" onSubmit={confirmContact}>
                  <h3>Your contact details</h3>
                  <div className="contact-fields">
                    <label>
                      Company name
                      <input ref={companyInput} autoComplete="organization" required pattern=".*\S.*"
                        value={company} onChange={event => setCompany(event.target.value)} />
                    </label>
                    <label>
                      Email
                      <input type="email" autoComplete="email" required
                        value={email} onChange={event => setEmail(event.target.value)} />
                    </label>
                  </div>
                  <button className="btn btn-primary" type="submit">Continue <ArrowRight size={16} aria-hidden="true" /></button>
                </form>
              ))}

              {exchanges.map(exchange => {
                const { id, at, message, reply } = exchange;
                return (
                  <div className="exchange" key={id}>
                    {message !== null && <CustomerMessage message={message} at={at} />}
                    <div className="agent-message">
                      <p className="agent-label">
                        Sales Agent · <time className="num" dateTime={at}>{timeFormat.format(new Date(at))}</time>
                      </p>
                      <p className="agent-bubble">
                        <Typewriter text={reply.message} animate={id === typingId}
                          onDone={() => setTypingId(current => current === id ? null : current)} />
                      </p>
                    </div>
                    {id !== typingId && (
                      <ReplyCards reply={reply} busy={Boolean(pending)}
                        onChoose={(choice, action) => choosePrice(exchange, choice, action)} />
                    )}
                  </div>
                );
              })}

              {pending?.kind === "conversation" && <>
                <CustomerMessage message={pending.display} at={pending.at} />
                <div className="log-progress">
                  <div className="steps" aria-hidden="true">{STEPS.map((label, i) => (
                    <span key={label} className={i === step ? "current" : undefined}>{i > 0 && " → "}{label}</span>
                  ))}</div>
                  <div className="skeleton" aria-hidden="true" /><span className="sr-only">The Sales Agent is reading your RFQ.</span>
                </div>
              </>}
              {pending?.kind === "restore" && <p className="typing-bubble">Loading your RFQ…</p>}
              {pending?.kind === "choice" && <p className="typing-bubble">Sales Agent is typing</p>}
              {error && <div className="error-block" role="alert">
                <span>{error.message}</span>
                {error.retry && <button type="button" onClick={() => { if (error.retry) void run(error.retry); }}>Retry</button>}
              </div>}
            </div>
          </div>
          {hasNewMessage && <button type="button" className="new-message" onClick={() => {
            if (log.current) log.current.scrollTop = log.current.scrollHeight;
            atBottom.current = true;
            setHasNewMessage(false);
          }}>New message <ArrowDown size={16} aria-hidden="true" /></button>}
        </div>

        <form className="composer" onSubmit={send}>
          {attachment && !activeToken && <div className="attachment-chip">
            <Paperclip size={16} aria-hidden="true" /><span>{attachment.name}</span>
            <button type="button" disabled={disabled} aria-label="Remove attachment" onClick={() => {
              setAttachment(null);
              setError(null);
              if (fileInput.current) fileInput.current.value = "";
            }}><X size={16} /></button>
          </div>}
          <div className="composer-row">
            {!activeToken && <>
              <button type="button" className="attach-button" aria-label="Attach drawing or PDF"
                title="Attach drawing or PDF" aria-describedby="attachment-formats" disabled={disabled}
                onClick={() => fileInput.current?.click()}>
                <Paperclip size={20} />
              </button>
              <small id="attachment-formats" className="sr-only">JPEG, PNG, WebP, or PDF, up to 10 MB.</small>
              <input hidden ref={fileInput} type="file" disabled={disabled} onChange={selectAttachment}
                accept=".jpg,.jpeg,.png,.webp,.pdf,image/jpeg,image/png,image/webp,application/pdf" />
            </>}
            <textarea ref={composer} rows={1} value={message} disabled={disabled}
              aria-label={activeToken ? "Your Clarification reply" : attachment ? "RFQ note (optional)" : "RFQ message"}
              placeholder={activeToken ? "Your reply…" : attachment ? "Add a note…" : "Describe your part…"}
              onChange={event => { setMessage(event.target.value); setError(null); }}
              onKeyDown={event => {
                if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault();
                  if (canSend) event.currentTarget.form?.requestSubmit();
                }
              }} />
            <button className="send-button" type="submit" disabled={!canSend} aria-label={activeToken ? "Send reply" : "Send RFQ"}><ArrowUp size={20} /></button>
          </div>
          <p className="composer-note">Replies are checked against our pricing rules.</p>
        </form>
      </section>
    </div>
  );
}
