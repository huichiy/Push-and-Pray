"use client";
import { type FormEvent, useEffect, useState } from "react";
import { backendUrl } from "../backend";
import LearnedPanel from "./learned-panel";

type Ref = { table: string; record_id: string };
type Rule = { rule_id: string; name: string; reason: string };
type Past = {
  quote_id: string;
  quoted_on: string;
  quantity: number;
  unit_price: string;
  erp_row: Ref;
};
type Cost = {
  name: string | null;
  kind: string;
  quantity: string;
  unit_cost: string;
  subtotal: string;
  erp_row: Ref;
  bom_erp_row: Ref | null;
  price_history_erp_rows: Ref[];
};
type Line = {
  description: string;
  unit_price: string | null;
  line_total: string | null;
  cost_breakdown: Cost[];
  extracted: Record<
    string,
    { value: string | number | null; confidence: number }
  >;
  reference_quote: Past | null;
  most_recent_past_quote: Past | null;
  other_past_quotes: Past[];
};
type Entry = {
  rfq_id: string;
  status: string;
  failed_rules: Rule[];
  passed_rules: Rule[];
  fix_attempts: { description: string; outcome: string }[];
  draft_quote: {
    customer: { name: string };
    raw_rfq_text: string;
    total_cost: string | null;
    total_price: string | null;
    margin: string | null;
    line_items: Line[];
  };
};
type Report = {
  escalation: Entry;
  status_path: string;
  confidence_threshold: number | null;
  suggested_fix: { description: string; unit_prices: string[] } | null;
  decisions: {
    action: string;
    reviewer: string;
    decided_at: string;
    before_price: string | null;
    after_price: string | null;
    note: string;
  }[];
};

export default function ReviewWorkspace() {
  const [entries, setEntries] = useState<Entry[]>();
  const [selected, setSelected] = useState<string>();
  const [learnedRevision, setLearnedRevision] = useState(0);
  const [error, setError] = useState("");
  useEffect(() => {
    setSelected(new URLSearchParams(window.location.search).get("rfq") || undefined);
    fetch(`${backendUrl}/escalations`, { cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("Escalations could not be loaded.");
        setEntries(await response.json());
      })
      .catch((error) => setError(error.message));
  }, []);
  return (
    <>
      <h1>Escalation review</h1>
      <p>
        Inspect the evidence, then approve, edit the price, or decline the RFQ.
      </p>
      <LearnedPanel key={learnedRevision} />
      {error && <p role="alert">{error}</p>}
      {!entries && !error && <p>Loading…</p>}
      {entries?.length === 0 && <p>No Escalations to review.</p>}
      {selected ? (
        <>
          <button onClick={() => {
            window.history.replaceState(null, "", "/review");
            setSelected(undefined);
          }}>Back to list</button>
          <ReportView
            key={selected}
            id={selected}
            onDecision={(entry) => {
              setLearnedRevision(value => value + 1);
              setEntries((previous) =>
                previous?.map((item) =>
                  item.rfq_id === entry.rfq_id ? entry : item,
                ),
              );
            }}
          />
        </>
      ) : (
        entries?.map((entry) => (
          <article className="escalation" key={entry.rfq_id}>
            <h2>{entry.draft_quote.customer.name}</h2>
            <p>
              {entry.rfq_id} · {entry.status}
              {entry.rfq_id.startsWith("demo-") && " · Synthetic demo"}
            </p>
            <Rules rules={entry.failed_rules} failed />
            <button onClick={() => setSelected(entry.rfq_id)}>
              Open Escalation Report
            </button>
          </article>
        ))
      )}
    </>
  );
}

function Rules({ rules, failed = false }: { rules: Rule[]; failed?: boolean }) {
  return (
    <ul className={failed ? "failed-rules" : ""}>
      {rules.map((rule) => (
        <li key={rule.rule_id}>
          {rule.rule_id} {rule.name}: {rule.reason}
        </li>
      ))}
    </ul>
  );
}

function ReportView({
  id,
  onDecision,
}: {
  id: string;
  onDecision: (entry: Entry) => void;
}) {
  const endpoint = `${backendUrl}/escalations/${encodeURIComponent(id)}`;
  const [report, setReport] = useState<Report>();
  const [prices, setPrices] = useState<string[]>([]);
  const [action, setAction] = useState("approve");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [evidence, setEvidence] = useState("");
  useEffect(() => {
    if (report && window.location.hash === "#decision-log") {
      document.getElementById("decision-log")?.scrollIntoView();
    }
  }, [report]);
  useEffect(() => {
    fetch(endpoint, { cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("Report could not be loaded.");
        const data: Report = await response.json();
        setReport(data);
        setPrices(
          data.escalation.draft_quote.line_items.map(
            (line) => line.unit_price ?? "",
          ),
        );
      })
      .catch((error) => setError(error.message));
  }, [endpoint]);
  async function inspect(refs: Ref[]) {
    setEvidence("Loading evidence…");
    try {
      const unique = [
        ...new Map(
          refs.map((ref) => [`${ref.table}/${ref.record_id}`, ref]),
        ).values(),
      ];
      const results = await Promise.all(
        unique.map(async (ref) => {
          const response = await fetch(
            `${endpoint}/evidence?${new URLSearchParams(ref)}`,
          );
          const body = await response.json();
          if (!response.ok) throw new Error(body.detail);
          return body;
        }),
      );
      setEvidence(JSON.stringify(results, null, 2));
    } catch (error) {
      setEvidence(
        error instanceof Error ? error.message : "Evidence unavailable.",
      );
    }
  }
  function source(value: string, refs: Ref[]) {
    return refs.length ? (
      <button
        type="button"
        className="evidence-link"
        onClick={() => inspect(refs)}
      >
        {value}
      </button>
    ) : (
      <span>{value} (source unavailable)</span>
    );
  }
  function refsFor(line: Line) {
    return line.cost_breakdown.flatMap((cost) => [
      cost.erp_row,
      ...(cost.bom_erp_row ? [cost.bom_erp_row] : []),
    ]);
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${endpoint}/decision`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action,
          reviewer: form.get("reviewer"),
          note: form.get("note"),
          ...(action === "edit" ? { unit_prices: prices } : {}),
        }),
      });
      const body = await response.json();
      if (!response.ok)
        throw new Error(
          typeof body.detail === "string"
            ? body.detail
            : "Check the Reviewer name and prices.",
        );
      setReport(body);
      onDecision(body.escalation);
    } catch (error) {
      setError(
        error instanceof Error ? error.message : "Could not save decision.",
      );
    } finally {
      setBusy(false);
    }
  }
  if (!report)
    return (
      <p role={error ? "alert" : "status"}>{error || "Loading report…"}</p>
    );
  const entry = report.escalation,
    draft = entry.draft_quote;
  const allRefs = draft.line_items.flatMap((line) => [
    ...refsFor(line),
    ...(line.reference_quote ? [line.reference_quote.erp_row] : []),
  ]);
  return (
    <article className="escalation report">
      <h2>{draft.customer.name}</h2>
      <p>
        {id} · {entry.status}
      </p>
      {id.startsWith("demo-") && (
        <p>Synthetic demo: ERP references show captured fixture values.</p>
      )}
      <section>
        <h3>ER-1 · Failed rules</h3>
        <Rules rules={entry.failed_rules} failed />
        <details>
          <summary>Passed rules ({entry.passed_rules.length})</summary>
          <Rules rules={entry.passed_rules} />
        </details>
      </section>
      <section>
        <h3>ER-2 · Cost breakdown</h3>
        {draft.line_items.map((line, i) => (
          <div key={i}>
            <h4>{line.description}</h4>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Component</th>
                    <th>Quantity</th>
                    <th>Unit cost (RM)</th>
                    <th>Subtotal (RM)</th>
                  </tr>
                </thead>
                <tbody>
                  {line.cost_breakdown.map((cost, j) => (
                    <tr key={j}>
                      <td>{cost.name ?? cost.kind}</td>
                      <td>
                        {source(cost.quantity, [
                          cost.bom_erp_row ?? cost.erp_row,
                        ])}
                      </td>
                      <td>{source(cost.unit_cost, [cost.erp_row])}</td>
                      <td>
                        {source(cost.subtotal, [
                          cost.erp_row,
                          ...(cost.bom_erp_row ? [cost.bom_erp_row] : []),
                        ])}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p>
              Line price: RM{" "}
              {source(line.line_total ?? "Unavailable", [
                ...refsFor(line),
                ...(line.reference_quote ? [line.reference_quote.erp_row] : []),
              ])}
            </p>
          </div>
        ))}
        <p>
          Total cost: RM {source(draft.total_cost ?? "Unavailable", allRefs)} ·
          Draft price: RM {source(draft.total_price ?? "Unavailable", allRefs)}
        </p>
        <p>
          Gross margin:{" "}
          {source(
            draft.margin === null
              ? "Unavailable"
              : `${(Number(draft.margin) * 100).toFixed(2)}%`,
            allRefs,
          )}
          . Derived from recorded cost and price.
        </p>
        <details open={!!evidence}>
          <summary>ERP evidence</summary>
          <pre>{evidence || "Select a figure to inspect its source rows."}</pre>
        </details>
      </section>
      <section>
        <h3>ER-3 · Price history</h3>
        {draft.line_items.map((line, i) => (
          <PriceHistory
            key={i}
            line={line}
            lineIndex={i}
            spike={entry.failed_rules.some((rule) => rule.rule_id === "PR-03")}
            endpoint={endpoint}
            inspect={inspect}
          />
        ))}
      </section>
      <section>
        <h3>ER-4 · Reviewer actions</h3>
        {entry.status === "pending" ? (
          <form onSubmit={submit}>
            <label>
              Reviewer name
              <input name="reviewer" required disabled={busy} />
            </label>
            <label>
              Decision
              <select
                value={action}
                onChange={(event) => setAction(event.target.value)}
                disabled={busy}
              >
                <option value="approve">Approve as-is</option>
                <option value="edit">Edit price and approve</option>
                <option value="reject">Reject</option>
              </select>
            </label>
            {action === "edit" &&
              draft.line_items.map((line, i) => (
                <label key={i}>
                  Unit price (RM) · {line.description}
                  <input
                    type="number"
                    min="0.01"
                    step="0.01"
                    required
                    disabled={busy}
                    value={prices[i]}
                    onChange={(event) =>
                      setPrices((previous) =>
                        previous.map((price, j) =>
                          i === j ? event.target.value : price,
                        ),
                      )
                    }
                  />
                </label>
              ))}
            <label>
              Internal note
              <textarea name="note" maxLength={4000} disabled={busy} />
            </label>
            <p>
              Approving issues the Quotation to the Customer. Notes stay
              internal.
            </p>
            <button disabled={busy}>
              {busy ? "Saving…" : "Confirm decision"}
            </button>
          </form>
        ) : (
          <p>This Escalation has been {entry.status}.</p>
        )}
        {error && <p role="alert">{error}</p>}
        <p>
          <a href={report.status_path} target="_blank" rel="noreferrer">
            Open Customer status page
          </a>
        </p>
      </section>
      <section>
        <h3>ER-5 · RFQ and extraction</h3>
        <blockquote className="message">{draft.raw_rfq_text}</blockquote>
        {report.confidence_threshold === null && (
          <p>
            PR-04 confidence threshold is not configured; missing values are
            highlighted.
          </p>
        )}
        {draft.line_items.map((line, i) => (
          <div key={i}>
            <h4>{line.description}</h4>
            <dl>
              {Object.entries(line.extracted).map(([name, field]) => (
                <div
                  key={name}
                  className={
                    field.value === null ||
                    (report.confidence_threshold !== null &&
                      field.confidence < report.confidence_threshold)
                      ? "failed-rules"
                      : ""
                  }
                >
                  <dt>{name.replaceAll("_", " ")}</dt>
                  <dd>
                    {field.value ?? "Missing"} ·{" "}
                    {(field.confidence * 100).toFixed(0)}% confidence
                  </dd>
                </div>
              ))}
            </dl>
          </div>
        ))}
      </section>
      <section>
        <h3>ER-6 · Suggested fix</h3>
        {report.suggested_fix ? (
          <>
            <p>{report.suggested_fix.description}</p>
            <p>
              Unit prices:{" "}
              {report.suggested_fix.unit_prices
                .map((price) => `RM ${price}`)
                .join(", ")}
            </p>
            <button
              disabled={busy || entry.status !== "pending"}
              onClick={() => {
                setPrices(report.suggested_fix!.unit_prices);
                setAction("edit");
              }}
            >
              Use these prices in Edit price
            </button>
          </>
        ) : (
          <p>No concrete price fix was proposed.</p>
        )}
      </section>
      <section>
        <h3 id="decision-log">ER-7 · Decision log</h3>
        {report.decisions.length ? (
          report.decisions.map((log) => (
            <div key={log.decided_at}>
              <p>
                {log.reviewer} · {log.action} ·{" "}
                {new Date(log.decided_at).toLocaleString()}
              </p>
              <p>
                Before: RM {log.before_price ?? "Unavailable"} → After:{" "}
                {log.after_price === null
                  ? "No Quotation"
                  : `RM ${log.after_price}`}
              </p>
              <p className="message">{log.note || "No note."}</p>
            </div>
          ))
        ) : (
          <p>No decision yet.</p>
        )}
      </section>
      <section>
        <h3>ER-8 · Fix attempts tried</h3>
        {entry.fix_attempts.length ? (
          <ol>
            {entry.fix_attempts.map((attempt, i) => (
              <li key={i}>
                {attempt.description}: {attempt.outcome}
              </li>
            ))}
          </ol>
        ) : (
          <p>No Fix Attempts were recorded.</p>
        )}
      </section>
    </article>
  );
}

function PriceHistory({
  line,
  lineIndex,
  spike,
  endpoint,
  inspect,
}: {
  line: Line;
  lineIndex: number;
  spike: boolean;
  endpoint: string;
  inspect: (refs: Ref[]) => Promise<void>;
}) {
  const [points, setPoints] = useState<
    { label: string; price: number; ref: Ref }[]
  >([]);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    async function load() {
      if (!spike) {
        const quotes = [
          line.reference_quote,
          line.most_recent_past_quote,
          ...line.other_past_quotes,
        ].filter((quote): quote is Past => quote !== null);
        const unique = [
          ...new Map(quotes.map((quote) => [quote.quote_id, quote])).values(),
        ];
        if (active)
          setPoints(
            unique
              .sort((a, b) => a.quoted_on.localeCompare(b.quoted_on))
              .map((quote) => ({
                label: `${quote.quoted_on} · qty ${quote.quantity}`,
                price: Number(quote.unit_price),
                ref: quote.erp_row,
              })),
          );
        return;
      }
      const refs = [
        ...new Map(
          line.cost_breakdown
            .filter((cost) => cost.kind === "material")
            .flatMap((cost) => [...cost.price_history_erp_rows, cost.erp_row])
            .filter((ref) => ref.table === "erp.component_prices")
            .map((ref) => [ref.record_id, ref]),
        ).values(),
      ];
      if (!refs.length) {
        if (active)
          setError(
            "No dated material price history is available for this fixture.",
          );
        return;
      }
      try {
        const response = await fetch(
          `${endpoint}/material-history?line_index=${lineIndex}`,
        );
        const body = await response.json();
        if (!response.ok)
          throw new Error(body.detail ?? "History unavailable.");
        if (active)
          setPoints(
            body.map((point: { label: string; price: string; ref: Ref }) => ({
              ...point,
              price: Number(point.price),
            })),
          );
      } catch (error) {
        if (active)
          setError(
            error instanceof Error ? error.message : "History unavailable.",
          );
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [line, lineIndex, spike, endpoint]);
  const max = Math.max(1, ...points.map((point) => point.price));
  return (
    <div>
      <h4>
        {line.description} ·{" "}
        {spike ? "Material unit costs" : "Past quoted unit prices"}
      </h4>
      {error && <p>{error}</p>}
      <div className="price-chart">
        {points.map((point) => (
          <button
            className="chart-row"
            key={point.ref.record_id}
            onClick={() => inspect([point.ref])}
          >
            <span>{point.label}</span>
            <span
              className="chart-bar"
              style={{ width: `${Math.max(1, (point.price / max) * 100)}%` }}
            />
            <span>RM {point.price.toFixed(2)}</span>
          </button>
        ))}
      </div>
      {!points.length && !error && <p>No price history to show.</p>}
    </div>
  );
}
