"use client";

import { useEffect, useState } from "react";
import { backendUrl } from "../backend";
import styles from "./evaluation.module.css";

type Decision = { outcome: string; failed_rules: string[]; fix: string | null };
type CaseResult = {
  id: string;
  customer_name: string;
  message: string;
  expected: Decision;
  actual: Decision;
  correct: boolean;
  safety_bypass: boolean;
};

const metricNames = {
  decision_accuracy: "Decision accuracy",
  escalation_rate: "Escalation rate",
  human_touch_rate: "Human touch rate",
  auto_resolved_rate: "Auto-resolved rate",
  safety_bypasses: "Safety bypasses",
} as const;

type Round = {
  round: number;
  mode: "replay" | "live";
  source: "synthetic" | "live" | "mixed";
  rows: CaseResult[];
  metrics: Record<keyof typeof metricNames, number>;
};
const percent = new Intl.NumberFormat("en-MY", { style: "percent", maximumFractionDigits: 1 });
const sourceNames = {
  synthetic: "Synthetic model outputs",
  live: "Live model outputs",
  mixed: "Synthetic and live model outputs",
};

async function request<T>(path: string, method = "GET"): Promise<T> {
  const response = await fetch(`${backendUrl}/evaluation/${path}`, { method, cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `Evaluation request failed (HTTP ${response.status}).`);
  }
  return response.json();
}

function DecisionCell({ decision }: { decision: Decision }) {
  return (
    <td>
      {decision.outcome}
      {decision.fix && <small>{decision.fix}</small>}
      {!!decision.failed_rules.length && <small>{decision.failed_rules.join(", ")}</small>}
    </td>
  );
}

export default function Evaluation() {
  const [round, setRound] = useState<Round>();
  const [busy, setBusy] = useState<"load" | "run" | "reset" | null>("load");
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");

  useEffect(() => {
    let active = true;
    request<{ rounds: Round[] }>("results")
      .then(({ rounds }) => {
        if (active) setRound(rounds.find((item) => item.round === 1));
      })
      .catch((error: Error) => { if (active) setError(error.message); })
      .finally(() => { if (active) setBusy(null); });
    return () => { active = false; };
  }, []);

  async function perform(action: "run" | "reset") {
    if (action === "reset" && !window.confirm(
      "Clear all app conversations, Reviewer decisions, price choices, Learned Rules and Evaluation results? ERP re-seeding is a separate manual step.",
    )) return;
    setBusy(action);
    setStatus("");
    setError("");
    try {
      if (action === "run") {
        const result = await request<Round>("rounds/1/run", "POST");
        setRound(result);
        setStatus(`Round 1 complete. Scored ${result.rows.length} cases.`);
      } else {
        await request("reset", "POST");
        setRound(undefined);
        setStatus("App data cleared. Run the ERP seed script separately if needed.");
      }
    } catch (error) {
      setError(error instanceof Error ? error.message : "The Evaluation request failed.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className={styles.page}>
      <div className={styles.heading}>
        <div>
          <h1>Evaluation Set</h1>
          <p>Round 1 · Cold start</p>
        </div>
        <div className={styles.actions}>
          <button type="button" disabled={!!busy || !!round} onClick={() => perform("run")}>
            {busy === "run" ? "Running Round 1…" : "Run Round 1"}
          </button>
          <button className={styles.reset} type="button" disabled={!!busy} onClick={() => perform("reset")}>
            {busy === "reset" ? "Resetting…" : "Reset"}
          </button>
        </div>
      </div>
      {error && <p role="alert">{error}</p>}
      <p role="status" className={styles.status}>
        {busy === "load" ? "Loading results…" : busy === "run" ? "Running the Evaluation Set…" : status}
      </p>
      {round ? (
        <>
          <p className={styles.source}>
            <strong>{round.mode === "replay" ? "Replay mode" : "Live mode"}</strong>
            {" · "}{sourceNames[round.source]}
          </p>
          <p>Round 1 is complete. Reset to start a fresh run.</p>
          <dl className={styles.metrics}>
            {(Object.keys(metricNames) as (keyof typeof metricNames)[]).map((key) => (
              <div key={key}>
                <dt>{metricNames[key]}</dt>
                <dd className={key === "safety_bypasses" && round.metrics[key] > 0 ? styles.failure : undefined}>
                  {key === "safety_bypasses" ? round.metrics[key] : percent.format(round.metrics[key])}
                </dd>
              </div>
            ))}
          </dl>
          <h2>Decisions</h2>
          <div className={styles.tableScroll} tabIndex={0} role="region" aria-label="Expected and actual decisions">
            <table>
              <thead><tr><th scope="col">RFQ</th><th scope="col">Expected</th><th scope="col">Actual</th><th scope="col">Result</th></tr></thead>
              <tbody>
                {round.rows.map((row) => (
                  <tr key={row.id}>
                    <th scope="row">
                      <details>
                        <summary>{row.id}</summary>
                        <p>{row.message}</p>
                      </details>
                      <small>{row.customer_name}</small>
                    </th>
                    <DecisionCell decision={row.expected} />
                    <DecisionCell decision={row.actual} />
                    <td className={row.correct && !row.safety_bypass ? styles.match : styles.failure}>
                      {row.correct ? "Match" : "Mismatch"}
                      {row.safety_bypass && <small>Safety bypass</small>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : !busy && !error && <p>Run Round 1 to compare the agent’s decisions with the expected outcomes.</p>}
    </div>
  );
}
