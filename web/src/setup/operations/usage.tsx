import type { Operations } from "../../journal/operations";

const purpose = {
  review: "Independent review",
  investigation: "Investigation",
  control: "Original copy",
  treatment: "Corrected copy",
  recheck: "Demo recheck",
};

type Usage = Operations["usage"][number];

function tokens(row: Usage, amount: string) {
  if (row.incomplete === "0") return amount;
  return amount === "0" ? "Unconfirmed" : `At least ${amount}`;
}

/** Keep reported tokens distinct from elapsed provider time and actual charges. */
export function UsageBreakdown({ usage }: { usage: Operations["usage"] }) {
  if (usage.length === 0) {
    return <p className="text-sm text-muted">No usage recorded yet.</p>;
  }
  const incomplete = usage.some((item) => item.incomplete !== "0");
  return (
    <details className="content-field">
      <summary>Usage by model and purpose</summary>
      <div className="content-part divide-y divide-rule text-sm">
        {incomplete && (
          <p className="pb-3 text-muted">
            Some receipts lack token counts. Reported totals are lower bounds.
          </p>
        )}
        {usage.map((row) => (
          <section
            key={JSON.stringify([row.purpose, row.provider, row.model])}
            className="space-y-2 py-3"
          >
            <div className="flex flex-wrap items-baseline justify-between gap-x-2">
              <h3 className="font-semibold">{purpose[row.purpose]}</h3>
              <span className="wrap-anywhere text-muted">
                {row.provider === "local" ? "Local" : "Codex"} · {row.model}
              </span>
            </div>
            <dl className="grid grid-cols-2 gap-x-3 gap-y-1 tabular-nums sm:grid-cols-4 [&_dt]:text-muted [&_dd]:wrap-anywhere [&_dd]:font-medium">
              <div>
                <dt>Input tokens</dt>
                <dd>{tokens(row, row.input_tokens)}</dd>
              </div>
              <div>
                <dt>Cached input</dt>
                <dd>{tokens(row, row.cached_input_tokens)}</dd>
              </div>
              <div>
                <dt>Output tokens</dt>
                <dd>{tokens(row, row.output_tokens)}</dd>
              </div>
              <div>
                <dt>Elapsed</dt>
                <dd>{row.elapsed_ms} ms</dd>
              </div>
              {row.provider === "codex" && (
                <>
                  <div>
                    <dt>Estimated credits</dt>
                    <dd>{row.estimated_credits ?? "Unknown"}</dd>
                  </div>
                  <div>
                    <dt>Charged credits</dt>
                    <dd>{row.charged_credits ?? "Unknown"}</dd>
                  </div>
                </>
              )}
            </dl>
            <p className="text-muted">
              {row.attempts} {row.attempts === "1" ? "attempt" : "attempts"}
              {row.failed !== "0" && ` · ${row.failed} failed`}
              {row.incomplete !== "0" && ` · ${row.incomplete} incomplete`}
            </p>
          </section>
        ))}
      </div>
    </details>
  );
}
