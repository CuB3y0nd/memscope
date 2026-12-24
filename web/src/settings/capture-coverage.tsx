import { DetailDialog } from "../ui/detail-dialog";
import { useQuery } from "@tanstack/react-query";
import { readJournal } from "../journal/client";
import { sourceCoverage } from "../journal/evidence/coverage";
import { Loading, ReadError } from "../ui/status";

const gapReason = {
  capture_failed: "Capture failed",
  queue_full: "Capture queue was full",
  acknowledgement_unconfirmed: "Delivery could not be confirmed",
} as const;

/** Show reported loss separately from the Journal's connection and activity. */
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
  return (
    <section>
      <h3>{label}</h3>
      {coverage.isPending && <Loading>Checking capture coverage…</Loading>}
      {coverage.isError && <ReadError error={coverage.error} />}
      {coverage.data && (
        <>
          <p>
            {coverage.data.status === "partial"
              ? "Known capture gaps"
              : "Capture completeness unverified"}
          </p>
          {coverage.data.gaps.length > 0 && (
            <ul className="reference-list">
              {coverage.data.gaps.map(({ report }) => (
                <li key={report.gap_id}>
                  {gapReason[report.reason]}
                  <span className="text-muted">
                    {" · "}
                    {report.first_sequence === report.last_sequence
                      ? `Sequence ${report.first_sequence}`
                      : `Sequences ${report.first_sequence}–${report.last_sequence}`}
                    {report.session_id && ` · Session ${report.session_id}`}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {coverage.data.gaps.length > 0 && (
            <DetailDialog
              title={`${label} Reports`}
              action="View capture reports"
            >
              <ul className="divide-y divide-rule">
                {coverage.data.gaps.map(({ report }) => (
                  <li key={report.gap_id} className="py-2">
                    <h4>{gapReason[report.reason]}</h4>
                    <dl className="details">
                      <div>
                        <dt>Producer</dt>
                        <dd>{report.producer_id}</dd>
                      </div>
                      <div>
                        <dt>Epoch</dt>
                        <dd>{report.producer_epoch}</dd>
                      </div>
                      <div>
                        <dt>Sequence</dt>
                        <dd>
                          {report.first_sequence}–{report.last_sequence}
                        </dd>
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
          )}
          {coverage.data.truncated && (
            <p className="text-muted">Showing the latest reports.</p>
          )}
        </>
      )}
    </section>
  );
}
