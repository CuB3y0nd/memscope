import { useQuery } from "@tanstack/react-query";
import { readJournal } from "../journal/client";
import { sourceCoverage } from "../journal/evidence/coverage";
import { DetailDialog } from "../ui/detail-dialog";
import { ReadError } from "../ui/status";

const gapReason = {
  capture_failed: "Capture failed",
  queue_full: "Capture queue was full",
  acknowledgement_unconfirmed: "Delivery could not be confirmed",
} as const;

/** Surface reported gaps under their SDK source with exact ranges on demand. */
export function CaptureCoverage({
  label,
  source,
}: {
  label: string;
  source: string;
}) {
  const coverage = useQuery({
    queryKey: ["source-coverage", source],
    queryFn: ({ signal }) =>
      readJournal(
        `sources/${encodeURIComponent(source)}/coverage`,
        sourceCoverage,
        signal,
      ),
  });
  if (coverage.isError) return <ReadError error={coverage.error} />;
  if (!coverage.data?.gaps.length) return null;
  const { gaps, status, truncated } = coverage.data;
  const reports = `${gaps.length.toLocaleString()}${truncated ? "+" : ""} capture ${gaps.length === 1 && !truncated ? "report" : "reports"}`;
  return (
    <div className="settings-capture">
      <span className={status === "partial" ? "text-warn" : "text-muted"}>
        {status === "partial"
          ? "Capture gaps reported"
          : "Delivery unconfirmed"}
      </span>
      <DetailDialog title={`${label} Capture`} action={`View ${reports}`}>
        <ul className="divide-y divide-rule">
          {gaps.map(({ report }) => (
            <li key={report.gap_id} className="settings-capture-report">
              <h3>{gapReason[report.reason]}</h3>
              <p>
                {report.first_sequence === report.last_sequence
                  ? `Sequence ${report.first_sequence}`
                  : `Sequences ${report.first_sequence}–${report.last_sequence}`}
              </p>
              <dl className="details">
                <div>
                  <dt>Producer</dt>
                  <dd>{report.producer_id}</dd>
                </div>
                <div>
                  <dt>Epoch</dt>
                  <dd>{report.producer_epoch}</dd>
                </div>
                {report.session_id && (
                  <div>
                    <dt>Session</dt>
                    <dd>{report.session_id}</dd>
                  </div>
                )}
              </dl>
            </li>
          ))}
        </ul>
      </DetailDialog>
    </div>
  );
}
