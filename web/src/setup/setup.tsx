import { useSettings } from "../journal/use-settings";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Cable, Gauge } from "lucide-react";
import { readJournal } from "../journal/client";
import { eventPage } from "../journal/evidence/event";
import { capturedEvent } from "../journal/evidence/references";
import { health } from "../journal/settings";
import { ReceiptTime } from "../evidence/activity/receipt-time";
import { EvidenceLink } from "../evidence/links";
import { eventTitle } from "../evidence/activity/event-title";
import { Loading, ReadError, Unknown } from "../ui/status";
import { OperationsPanel } from "./operations/panel";
import { CaptureCoverage } from "./capture-coverage";
import { SdkExamplesPanel } from "./integration/examples-panel";

const runtimeCapabilities = [
  ["observations", "Observation"],
  ["findings", "Findings"],
  ["checks", "Registered checks"],
  [
    "experiments",
    "Approved comparisons",
    "View comparisons from a finding. Starting an experiment requires separate authorization.",
  ],
  [
    "analyst",
    "Analyst dispatch",
    "Prepare investigations from a finding. Sending evidence to an Analyst requires separate authorization.",
  ],
  [
    "apply",
    "Repair authorization",
    "An operator applies the repair outside Workbench on a registered, stopped test instance. Open the comparison to see the latest recheck.",
  ],
] as const;

/** Show recorded SDK activity and diagnostics for the configured deployment. */
export function Setup() {
  const status = useQuery({
    queryKey: ["health"],
    queryFn: ({ signal }) => readJournal("health", health, signal),
  });
  const recent = useQuery({
    queryKey: ["setup-latest-event"],
    queryFn: ({ signal }) =>
      readJournal("events?include_runs=true&limit=1", eventPage, signal),
  });
  const { capabilities, deployment } = useSettings();
  const latest = recent.data?.events[0];
  const registered = deployment?.capture_sources;
  const connected =
    registered?.backend_connection_confirmed ||
    registered?.execution_connection_confirmed;
  const profile = registered?.backend_profile;

  return (
    <main className="setup">
      <h1>Setup</h1>
      <div className="setup-grid">
        <section className="surface setup-section">
          <div className="section-head">
            <h2>
              <Cable aria-hidden="true" size={18} /> SDK activity
            </h2>
          </div>
          <div className="section-body detail-stack">
            <p className="font-semibold text-accent">
              {connected ? "SDK connection verified" : "SDK not connected"}
            </p>
            {!connected && (
              <Link className="evidence-link" to="/setup/connect">
                Open the SDK connection guide
              </Link>
            )}
            {capabilities.isPending && (
              <Loading>Loading registered sources…</Loading>
            )}
            {capabilities.isError && <ReadError error={capabilities.error} />}
            {registered && (
              <dl className="details">
                <div>
                  <dt>Memory backend</dt>
                  <dd>
                    {registered.backend_connection_confirmed
                      ? "Connection confirmed"
                      : "Connection unconfirmed"}
                  </dd>
                </div>
                <div>
                  <dt>Agent execution</dt>
                  <dd>
                    {registered.execution_connection_confirmed
                      ? "Connection confirmed"
                      : "Connection unconfirmed"}
                  </dd>
                </div>
              </dl>
            )}
            {registered && (
              <details className="content-field">
                <summary>Connection details</summary>
                <dl className="details">
                  <div>
                    <dt>Memory source</dt>
                    <dd>{registered.backend_source_id}</dd>
                  </div>
                  <div>
                    <dt>Agent source</dt>
                    <dd>{registered.execution_source_id}</dd>
                  </div>
                </dl>
                {profile && (
                  <p>
                    {profile.adapter} {profile.version}
                  </p>
                )}
              </details>
            )}
            {recent.isPending && (
              <Loading>Checking for captured evidence…</Loading>
            )}
            {recent.isError && <ReadError error={recent.error} />}
            {latest && (
              <div>
                <p className="text-muted">Latest Journal entry</p>
                <EvidenceLink
                  reference={capturedEvent(
                    latest.source_id,
                    latest.observation.event_id,
                  )}
                >
                  {eventTitle(latest.observation.payload)}
                </EvidenceLink>
                <p>
                  <ReceiptTime value={latest.received_at} />
                </p>
              </div>
            )}
            {recent.isSuccess && !latest && (
              <Unknown>No observations recorded yet.</Unknown>
            )}
            {registered && (
              <>
                <CaptureCoverage
                  label="Backend capture"
                  source={registered.backend_source_id}
                />
                <CaptureCoverage
                  label="Execution capture"
                  source={registered.execution_source_id}
                />
              </>
            )}
            <SdkExamplesPanel />
          </div>
        </section>
        <div className="grid min-w-0 gap-4">
          <section
            className="surface setup-section"
            aria-labelledby="diagnostics-title"
          >
            <div className="section-head">
              <h2 id="diagnostics-title">
                <Gauge aria-hidden="true" size={18} /> Diagnostics
              </h2>
            </div>
            <div className="section-body">
              {capabilities.isPending && (
                <Loading>Checking runtime availability…</Loading>
              )}
              {capabilities.isError && <ReadError error={capabilities.error} />}
              <dl className="capabilities">
                <div>
                  <dt>Storage</dt>
                  <dd
                    className={status.isSuccess ? "text-accent" : "text-muted"}
                  >
                    {status.isPending ? (
                      <Loading>Checking storage…</Loading>
                    ) : status.isSuccess ? (
                      "Reachable"
                    ) : (
                      "Unverified"
                    )}
                  </dd>
                  {status.isError && (
                    <dd className="col-span-full">
                      <ReadError error={status.error} />
                    </dd>
                  )}
                </div>
                {deployment &&
                  runtimeCapabilities.map(([key, label, note]) => (
                    <div key={key}>
                      <dt>{label}</dt>
                      <dd
                        className={
                          deployment[key] === "available"
                            ? "text-accent"
                            : "text-muted"
                        }
                      >
                        {deployment[key] === "available"
                          ? "Available"
                          : key === "apply"
                            ? "Operator only"
                            : key === "analyst"
                              ? "Review only"
                              : "Unavailable"}
                      </dd>
                      {note && (
                        <dd className="col-span-full text-sm text-muted">
                          {note}
                        </dd>
                      )}
                    </div>
                  ))}
              </dl>
            </div>
          </section>
          <OperationsPanel />
        </div>
      </div>
    </main>
  );
}
