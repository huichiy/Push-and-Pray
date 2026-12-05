"use client";

import { useEffect, useState } from "react";
import { backendUrl } from "../backend";

type PanelEntry = {
  id: number;
  customer_name?: string;
  customer_email: string;
  rule_id: string;
  part_family: string;
  source_rfq_id: string;
  created_at: string;
  times_fired: number;
};
type LearnedRule = PanelEntry & { source_decision: string; adjustment: string };
type TrustThreshold = PanelEntry & { threshold: string | null; source_rfq_ids: string[] };
type Item = LearnedRule | TrustThreshold;

function itemPath(item: Item) {
  return "threshold" in item ? `trust-thresholds/${item.id}` : String(item.id);
}

const conditions: Record<string, string> = {
  "PR-02": "orders below the usual margin",
  "PR-03": "orders affected by a price spike",
  "PR-04": "orders with unconfirmed specifications",
  "PR-05": "rush orders",
  "PR-07": "orders with a price discrepancy",
};
const percent = new Intl.NumberFormat("en-MY", { style: "percent", maximumFractionDigits: 4 });
const date = new Intl.DateTimeFormat("en-MY", { dateStyle: "medium", timeZone: "Asia/Kuala_Lumpur" });

function description(rule: Item) {
  if ("threshold" in rule) {
    const scope = `${rule.part_family} orders from ${rule.customer_name || rule.customer_email}`;
    return rule.rule_id === "PR-02"
      ? `Accept margins of ${percent.format(Number(rule.threshold))} or higher on ${scope}.`
      : `Accept price differences from previous quotes on ${scope}.`;
  }
  const adjustment = Number(rule.adjustment);
  const priceChange = adjustment >= 0 ? `+${percent.format(adjustment)} surcharge` : `${percent.format(-adjustment)} reduction`;
  return `Offer ${rule.customer_name || rule.customer_email} a ${priceChange} on ${conditions[rule.rule_id] || "orders"} for ${rule.part_family} parts.`;
}

export default function LearnedPanel() {
  const [items, setItems] = useState<Item[]>();
  const [working, setWorking] = useState<string>();
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    async function load<T>(suffix: string): Promise<T[]> {
      const response = await fetch(`${backendUrl}/learned${suffix}`, { cache: "no-store", signal: controller.signal });
      if (!response.ok) throw new Error();
      return response.json();
    }
    Promise.all([load<LearnedRule>(""), load<TrustThreshold>("/trust-thresholds")])
      .then(([rules, thresholds]) => {
        if (!controller.signal.aborted) setItems([...rules, ...thresholds]);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError("The Learned panel could not be loaded.");
      });
    return () => controller.abort();
  }, [revision]);

  async function undo(rule: Item) {
    const path = itemPath(rule);
    const label = "threshold" in rule ? "Trust Threshold" : "Learned Rule";
    setWorking(path);
    setError("");
    setStatus("");
    try {
      const response = await fetch(`${backendUrl}/learned/${path}/undo`, { method: "POST" });
      if (!response.ok) throw new Error();
      setItems(previous => previous?.filter(item => itemPath(item) !== path));
      setStatus(`${label} undone for ${rule.customer_name || rule.customer_email}.`);
    } catch {
      setError(`Could not undo this ${label}. Refresh the list and try again.`);
    } finally {
      setWorking(undefined);
    }
  }

  return (
    <section className="learned-panel" aria-labelledby="learned-heading">
      <h2 id="learned-heading">Learned Rules and Trust Thresholds</h2>
      {error && <p role="alert">{error}{" "}<button className="evidence-link" onClick={() => { setError(""); setRevision(value => value + 1); }}>Refresh list</button></p>}
      {!items && !error && <p role="status">Loading Learned panel…</p>}
      {items?.length === 0 && <p>No active Learned Rules or Trust Thresholds.</p>}
      {!!items?.length && (
        <ul>
          {items.map(rule => (
            <li key={itemPath(rule)}>
              <div>
                <strong>{description(rule)}</strong>
                <p>{"threshold" in rule ? "Trust Threshold" : "Learned Rule"} · {rule.customer_email} · {rule.rule_id} · {rule.part_family}</p>
                <p>
                  {"threshold" in rule ? rule.source_rfq_ids.map((id, index) => (
                    <span key={id}>
                      {index > 0 && ", "}
                      <a href={`/review?rfq=${encodeURIComponent(id)}#decision-log`}>Approval {index + 1}</a>
                    </span>
                  )) : <a href={`/review?rfq=${encodeURIComponent(rule.source_rfq_id)}#decision-log`}>Reviewer {rule.source_decision}</a>}
                  {" · "}Created <time dateTime={rule.created_at}>{date.format(new Date(rule.created_at))}</time>
                  {" · "}Used {rule.times_fired} {rule.times_fired === 1 ? "time" : "times"}
                </p>
              </div>
              <button type="button" disabled={working !== undefined} onClick={() => undo(rule)}
                aria-label={`Undo ${"threshold" in rule ? "Trust Threshold" : "Learned Rule"} for ${rule.customer_email}, ${rule.rule_id}, ${rule.part_family}`}>
                {working === itemPath(rule) ? "Undoing…" : "Undo"}
              </button>
            </li>
          ))}
        </ul>
      )}
      {status && <p role="status">{status}</p>}
    </section>
  );
}
