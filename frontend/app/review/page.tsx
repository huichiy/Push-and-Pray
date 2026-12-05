import { backendUrl } from "../backend";

type PolicyCheckResult = {
  rule_id: string;
  name: string;
  reason: string;
};

type Escalation = {
  rfq_id: string;
  failed_rules: PolicyCheckResult[];
  passed_rules: PolicyCheckResult[];
};

async function getEscalations(): Promise<Escalation[] | null> {
  try {
    const response = await fetch(`${backendUrl}/escalations`, { cache: "no-store" });
    return response.ok ? await response.json() : null;
  } catch {
    return null;
  }
}

export default async function Review() {
  const escalations = await getEscalations();

  return (
    <>
      <h1>Fixture Escalations</h1>
      {escalations === null && <p role="alert">Escalations could not be loaded.</p>}
      {escalations?.length === 0 && <p>No Escalations to review.</p>}
      {escalations?.map((escalation) => (
        <article className="escalation" key={escalation.rfq_id}>
          <h2>{escalation.rfq_id}</h2>
          <h3>Failed rules</h3>
          <RuleResults rules={escalation.failed_rules} failed />
          <details>
            <summary>Passed rules ({escalation.passed_rules.length})</summary>
            <RuleResults rules={escalation.passed_rules} />
          </details>
        </article>
      ))}
    </>
  );
}

function RuleResults({ rules, failed = false }: { rules: PolicyCheckResult[]; failed?: boolean }) {
  return (
    <ul className={failed ? "failed-rules" : undefined}>
      {rules.map((rule) => (
        <li key={rule.rule_id}>
          <strong>{rule.rule_id} {rule.name}</strong>: {rule.reason}
        </li>
      ))}
    </ul>
  );
}
