import { Disclosure } from "../ui/disclosure";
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
                  <Disclosure label="Capture stream">
                    <dl className="details">
                      <div>
                        <dt>Producer</dt>
                        <dd className="mono wrap-anywhere">
                          {report.producer_id}
                        </dd>
                      </div>
                      <div>
                        <dt>Epoch</dt>
                        <dd className="mono wrap-anywhere">
                          {report.producer_epoch}
                        </dd>
                      </div>
                    </dl>
                  </Disclosure>
                </li>
              ))}
            </ul>
          )}
          {coverage.data.truncated && (
            <p className="text-muted">Showing the latest reports.</p>
          )}
        </>
      )}
    </section>
  );
}
