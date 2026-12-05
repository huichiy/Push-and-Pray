import { backendUrl } from "../../backend";
import type { Quotation } from "../../quotation";

export const dynamic = "force-dynamic";

export default async function Status({
  params,
}: {
  params: Promise<{ token: string }>;
}) {
  const { token } = await params;
  let result: { status: string; quotation: Quotation | null };
  try {
    const response = await fetch(
      `${backendUrl}/status/${encodeURIComponent(token)}`,
      { cache: "no-store" },
    );
    if (!response.ok)
      return (
        <>
          <h1>RFQ status</h1>
          <p role="alert">
            {response.status === 404
              ? "This status link could not be found."
              : "Status is temporarily unavailable. Please try again."}
          </p>
        </>
      );
    result = await response.json();
  } catch {
    return (
      <>
        <h1>RFQ status</h1>
        <p role="alert">Status is temporarily unavailable. Please try again.</p>
      </>
    );
  }
  return (
    <>
      <h1>RFQ status</h1>
      {result.status === "pending" ? (
        <p>
          Our team is reviewing your request. Please check back here for the
          outcome.
        </p>
      ) : result.status === "parked" ? (
        <p>Your request is saved. Please check back here for an update.</p>
      ) : result.status === "rejected" ? (
        <p>We’re unable to provide a Quotation for this request.</p>
      ) : (
        result.quotation && (
          <article className="quotation">
            <h2>{result.quotation.is_demo ? "Demo Quotation" : "Quotation"}</h2>
            <ul>
              {result.quotation.line_items.map((line, i) => (
                <li key={i}>
                  {line.quantity} × {line.part_name} at RM {line.unit_price}{" "}
                  each — RM {line.line_total}
                </li>
              ))}
            </ul>
            <strong>Total RM {result.quotation.total_price}</strong>
          </article>
        )
      )}
      <p>
        <a href={`/status/${encodeURIComponent(token)}`}>Refresh status</a>
      </p>
    </>
  );
}
