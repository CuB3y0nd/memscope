import { useQuery } from "@tanstack/react-query";
import { Cable, FileCheck2, Gauge } from "lucide-react";
import { readJournal } from "../journal/client";
import { eventPage } from "../journal/evidence/event";
import { capturedEvent } from "../journal/evidence/references";
import { health, settings } from "../journal/settings";
import { EvidenceLink } from "../evidence/links";
import { eventTitle } from "../evidence/event-title";
import { Loading, ReadError, Unknown } from "../ui/status";
import { CaptureCoverage } from "./capture-coverage";

const runtimeCapabilities = [
  ["observations", "Observation"],
  ["findings", "Findings"],
  ["experiments", "Isolated experiments"],
  ["analyst", "Analyst"],
  ["apply", "Authorized demo repair"],
] as const;

/** Report the observed Journal connection and distinct deployment capabilities. */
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
  const capabilities = useQuery({
    queryKey: ["settings"],
    queryFn: ({ signal }) => readJournal("settings", settings, signal),
  });
  const latest = recent.data?.events[0];
  const deployment = capabilities.isSuccess ? capabilities.data : undefined;
  const registered = deployment?.capture_sources;
  const profile = registered?.backend_profile;

  return (
    <main className="setup">
      <h1>Setup</h1>
      <div className="setup-grid">
        <section className="surface setup-section">
          <div className="section-head">
            <h2>
              <Cable aria-hidden="true" size={18} /> Connection
            </h2>
          </div>
          <div className="section-body detail-stack">
            {status.isPending && (
              <Loading>Checking Journal connection…</Loading>
            )}
            {status.isError && <ReadError error={status.error} />}
            {status.isSuccess && (
              <p className="text-accent font-semibold">
                Journal connection verified
              </p>
            )}
            {capabilities.isPending && (
              <Loading>Loading registered sources…</Loading>
            )}
            {capabilities.isError && <ReadError error={capabilities.error} />}
            {registered && (
              <dl className="details">
                <div>
                  <dt>Backend Adapter</dt>
                  <dd>{registered.backend_source_id}</dd>
                </div>
                <div>
                  <dt>Execution Hook</dt>
                  <dd>{registered.execution_source_id}</dd>
                </div>
              </dl>
            )}
            {registered && (
              <details>
                <summary>Connect a Python application</summary>
                <p>
                  Use the deployment's <code>memscope-sdk.toml</code> and
                  separate ingest credentials.
                </p>
                <pre>
                  <code>{`from memscope import MemScope

sdk = MemScope()
memory = sdk.instrument(memory)`}</code>
                </pre>
              </details>
            )}
            {profile && (
              <div>
                <p className="text-muted">Qualified adapter profile</p>
                <p>
                  {profile.adapter}{" "}
                  <span className="mono">{profile.version}</span>
                </p>
                <p className="text-muted">
                  Declared capture boundaries {profile.observations.join(", ")}
                </p>
              </div>
            )}
            {recent.isPending && (
              <Loading>Checking for captured evidence…</Loading>
            )}
            {recent.isError && <ReadError error={recent.error} />}
            {latest && (
              <div>
                <p className="text-muted">Latest observed event</p>
                <EvidenceLink
                  reference={capturedEvent(
                    latest.source_id,
                    latest.observation.event_id,
                  )}
                >
                  {eventTitle(latest.observation.payload)}
                </EvidenceLink>
                <p>
                  <time dateTime={latest.received_at}>
                    {new Date(latest.received_at).toLocaleString()}
                  </time>
                </p>
              </div>
            )}
            {recent.isSuccess && !latest && (
              <Unknown>No captured observations found.</Unknown>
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
          </div>
        </section>
        <section
          className="surface setup-section"
          aria-labelledby="rules-title"
        >
          <div className="section-head">
            <h2 id="rules-title">
              <FileCheck2 aria-hidden="true" size={18} /> Rules
            </h2>
          </div>
          <div className="section-body detail-stack">
            {capabilities.isPending && (
              <Loading>Checking rule availability…</Loading>
            )}
            {capabilities.isError && <ReadError error={capabilities.error} />}
            {deployment?.rules === "unavailable" && (
              <Unknown>
                MemSpec rules are unavailable in this deployment.
              </Unknown>
            )}
            {deployment?.rules === "available" && (
              <>
                <p>MemSpec rules are available in this deployment.</p>
                <p className="text-muted">
                  This view has no data on approved bindings or check coverage.
                </p>
              </>
            )}
          </div>
        </section>
        <section className="surface setup-section">
          <div className="section-head">
            <h2>
              <Gauge aria-hidden="true" size={18} /> Runtime &amp; Limits
            </h2>
          </div>
          <div className="section-body">
            {capabilities.isPending && (
              <Loading>Checking runtime availability…</Loading>
            )}
            {capabilities.isError && <ReadError error={capabilities.error} />}
            {deployment && (
              <dl className="capabilities">
                {runtimeCapabilities.map(([key, label]) => (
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
                        : "Unavailable"}
                    </dd>
                  </div>
                ))}
              </dl>
            )}
          </div>
        </section>
      </div>
    </main>
  );
}
