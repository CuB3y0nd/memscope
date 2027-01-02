import * as Tabs from "@radix-ui/react-tabs";
import { useLocation } from "@tanstack/react-router";
import type { z } from "zod";
import type {
  ExperimentReport,
  findingExperiments,
} from "../../journal/evidence/experiment";
import type { UsageRepair } from "../../journal/evidence/usage-repair";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { Comparison } from "./comparison";
import type { RepairScope } from "./decision";
import { Recovery } from "./recovery";
import { UsageRecovery } from "./usage-recovery";

/** Show the current repair results and let the reader switch to an earlier comparison. */
export function Verification({
  result,
  error,
  scope,
  usageRepair,
}: {
  result: z.infer<typeof findingExperiments> | undefined;
  error: Error | null;
  scope: RepairScope;
  usageRepair?: UsageRepair | undefined;
}) {
  const hash = useLocation({ select: (location) => location.hash });
  const reports = result?.experiments ?? [];
  const latest = reports[0];
  const selected =
    reports.find(
      ({ reference }) =>
        hash === "comparison-" + reference.id ||
        hash === "comparison-" + reference.id + "-" + reference.revision,
    ) ?? latest;
  return (
    <section
      className="surface finding-section finding-verification"
      id="repair-tests"
      aria-label="Experiment verification"
    >
      <h2>Repair Experiment</h2>
      {!result && !error && <Loading>Reading comparisons…</Loading>}
      {error && <ReadError error={error} />}
      {!error && result && !latest && (
        <Unknown>No comparison has been published for this finding.</Unknown>
      )}
      {!error &&
        selected &&
        (reports.length === 1 ? (
          <Report report={selected} scope={scope} usageRepair={usageRepair} />
        ) : (
          <Tabs.Root
            key={selected.reference.id}
            defaultValue={selected.reference.id}
            className="detail-tabs"
          >
            <Tabs.List aria-label="Comparisons">
              {reports.map(({ reference }, index) => (
                <Tabs.Trigger key={reference.id} value={reference.id}>
                  {index === 0 ? "Latest" : "Earlier " + String(index)}
                </Tabs.Trigger>
              ))}
            </Tabs.List>
            {reports.map((report) => (
              <Tabs.Content
                key={report.reference.id}
                value={report.reference.id}
              >
                <Report
                  report={report}
                  scope={scope}
                  usageRepair={usageRepair}
                />
              </Tabs.Content>
            ))}
          </Tabs.Root>
        ))}
      {!error && result?.truncated && (
        <p className="text-muted">
          Showing the eight most recent approved comparisons.
        </p>
      )}
    </section>
  );
}

function Report({
  report,
  scope,
  usageRepair,
}: {
  report: ExperimentReport;
  scope: RepairScope;
  usageRepair: UsageRepair | undefined;
}) {
  return (
    <div id={"comparison-" + report.reference.id} className="min-w-0">
      {usageRepair ? (
        <UsageRecovery report={report} repair={usageRepair} scope={scope} />
      ) : report.recovery ? (
        <Recovery report={report} evidence={report.recovery} scope={scope} />
      ) : (
        <Comparison report={report} />
      )}
    </div>
  );
}
