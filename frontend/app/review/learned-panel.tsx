"use client";

import { useEffect, useState } from "react";
import { backendUrl } from "../backend";

type LearnedRule = {
  id: number;
  customer_name?: string;
  customer_email: string;
  rule_id: string;
  part_family: string;
  source_rfq_id: string;
  source_decision: string;
  adjustment: string;
  created_at: string;
  times_fired: number;
};

const conditions: Record<string, string> = {
  "PR-02": "orders below the usual margin",
  "PR-03": "orders affected by a price spike",
  "PR-04": "orders with unconfirmed specifications",
  "PR-05": "rush orders",
  "PR-07": "orders with a price discrepancy",
};
const percent = new Intl.NumberFormat("en-MY", { style: "percent", maximumFractionDigits: 4 });
const date = new Intl.DateTimeFormat("en-MY", { dateStyle: "medium", timeZone: "Asia/Kuala_Lumpur" });

function description(rule: LearnedRule) {
  const adjustment = Number(rule.adjustment);
  const priceChange = adjustment >= 0 ? `+${percent.format(adjustment)} surcharge` : `${percent.format(-adjustment)} reduction`;
  return `Offer ${rule.customer_name || rule.customer_email} a ${priceChange} on ${conditions[rule.rule_id] || "orders"} for ${rule.part_family} parts.`;
}

export default function LearnedPanel() {
  const [items, setItems] = useState<LearnedRule[]>();
  const [working, setWorking] = useState<number>();
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    fetch(`${backendUrl}/learned`, { cache: "no-store", signal: controller.signal })
      .then(async response => {
        if (!response.ok) throw new Error();
        const rules: LearnedRule[] = await response.json();
        if (!controller.signal.aborted) setItems(rules);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError("Learned Rules could not be loaded.");
      });
    return () => controller.abort();
  }, [revision]);

  async function undo(rule: LearnedRule) {
    setWorking(rule.id);
    setError("");
    setStatus("");
    try {
      const response = await fetch(`${backendUrl}/learned/${rule.id}/undo`, { method: "POST" });
      if (!response.ok) throw new Error();
      setItems(previous => previous?.filter(item => item.id !== rule.id));
      setStatus(`Learned Rule undone for ${rule.customer_name || rule.customer_email}.`);
    } catch {
      setError("Could not undo this Learned Rule. Refresh the list and try again.");
    } finally {
      setWorking(undefined);
    }
  }

  return (
    <section className="learned-panel" aria-labelledby="learned-heading">
      <h2 id="learned-heading">Learned Rules</h2>
      {error && <p role="alert">{error}{" "}<button className="evidence-link" onClick={() => { setError(""); setRevision(value => value + 1); }}>Refresh list</button></p>}
      {!items && !error && <p role="status">Loading Learned Rules…</p>}
      {items?.length === 0 && <p>No active Learned Rules.</p>}
      {!!items?.length && (
        <ul>
          {items.map(rule => (
            <li key={rule.id}>
              <div>
                <strong>{description(rule)}</strong>
                <p>{rule.customer_email} · {rule.rule_id} · {rule.part_family}</p>
                <p>
                  <a href={`/review?rfq=${encodeURIComponent(rule.source_rfq_id)}#decision-log`}>Reviewer {rule.source_decision}</a>
                  {" · "}Created <time dateTime={rule.created_at}>{date.format(new Date(rule.created_at))}</time>
                  {" · "}Used {rule.times_fired} {rule.times_fired === 1 ? "time" : "times"}
                </p>
              </div>
              <button type="button" disabled={working !== undefined} onClick={() => undo(rule)}
                aria-label={`Undo Learned Rule for ${rule.customer_email}, ${rule.rule_id}, ${rule.part_family}`}>
                {working === rule.id ? "Undoing…" : "Undo"}
              </button>
            </li>
          ))}
        </ul>
      )}
      {status && <p role="status">{status}</p>}
    </section>
  );
}
