import type { Operations } from "../../journal/operations";

const provider = { local: "Local", codex: "Codex", kimi: "Kimi" };

const purpose = {
  review: "Independent review",
  screening: "Source checks",
  probe_review: "Experiment design review",
  verification: "Independent comparison",
  investigation: "Investigation",
  control: "Original copy",
  treatment: "Corrected copy",
  recheck: "Post-repair check",
};

type Usage = Operations["usage"][number];

function elapsed(milliseconds: string) {
  const total = BigInt(milliseconds);
  if (total < 1000n) return `${milliseconds} ms`;
  const fraction = (total % 1000n)
    .toString()
    .padStart(3, "0")
    .replace(/0+$/, "");
  return `${(total / 1000n).toString()}${fraction ? "." + fraction : ""} s`;
}

function tokens(row: Usage, amount: string) {
  const count = BigInt(amount).toLocaleString("en-US");
  if (row.incomplete === "0") return count;
  return amount === "0" ? "Unconfirmed" : `At least ${count}`;
}

/** Count attempts separately. A local inference receipt cannot establish an online charge. */
function Attempts({ usage }: { usage: Usage[] }) {
  const attempts = { local: 0n, codex: 0n, kimi: 0n };
  let failed = 0n;
  for (const row of usage) {
    attempts[row.provider] += BigInt(row.attempts);
    failed += BigInt(row.failed);
  }
  const online = usage.filter((row) => row.provider === "codex");
  // The ledger enforces the exact decimal limit. Round only for this summary.
  const known = online.every((row) => row.estimated_credits !== null);
  const total = online.reduce(
    (sum, row) => sum + Number(row.estimated_credits),
    0,
  );
  return (
    <div className="space-y-1 tabular-nums">
      {online.length > 0 && (
        <p className="font-medium">
          {known
            ? `Estimated Codex usage · ${total.toLocaleString("en-US", { maximumFractionDigits: 5 })} Credits`
            : "Codex usage · awaiting complete receipts"}
        </p>
      )}
      <p className="text-sm text-muted">
        Recorded model attempts · {attempts.local.toLocaleString()} local ·{" "}
        {attempts.codex.toLocaleString()} Codex
        {attempts.kimi > 0n && ` · ${attempts.kimi.toLocaleString()} Kimi`}
        {failed > 0n && ` · ${failed.toLocaleString()} failed or cancelled`}
      </p>
    </div>
  );
}

/** Keep reported tokens distinct from elapsed provider time and actual charges. */
export function UsageBreakdown({ usage }: { usage: Operations["usage"] }) {
  if (usage.length === 0) {
    return <p className="text-sm text-muted">No usage recorded yet.</p>;
  }
  const incomplete = usage.some((item) => item.incomplete !== "0");
  return (
    <div className="space-y-2">
      <Attempts usage={usage} />
      <details className="content-field">
        <summary>Usage by model and purpose</summary>
        <div className="content-part divide-y divide-rule text-sm">
          <p className="pb-3 text-muted">
            Input includes cached tokens. Elapsed time adds up model requests.
            {incomplete &&
              " Some receipts lack token counts. Reported totals are lower bounds."}
          </p>
          {usage.map((row) => (
            <section
              key={JSON.stringify([row.purpose, row.provider, row.model])}
              className="space-y-2 py-3"
            >
              <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                <h3 className="font-semibold">{purpose[row.purpose]}</h3>
                <span className="wrap-anywhere text-muted">
                  {provider[row.provider]} · {row.model}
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
                  <dd>{elapsed(row.elapsed_ms)}</dd>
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
                {row.failed !== "0" && ` · ${row.failed} failed or cancelled`}
                {row.incomplete !== "0" &&
                  ` · ${row.incomplete} with partial usage`}
              </p>
            </section>
          ))}
        </div>
      </details>
    </div>
  );
}
