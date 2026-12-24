import { useSettings } from "../journal/use-settings";
import { useQuery } from "@tanstack/react-query";
import { Cable, Gauge } from "lucide-react";
import { readJournal } from "../journal/client";
import { health } from "../journal/settings";
import { Loading, ReadError } from "../ui/status";
import { ModelsAndBudget } from "./operations/models-and-budget";
import { CaptureCoverage } from "./capture-coverage";
import { SdkExamplesPanel } from "./integration/examples-panel";

const runtimeCapabilities = [
  ["observations", "Observation"],
  ["findings", "Findings"],
  ["checks", "Registered Checks"],
  [
    "experiments",
    "Approved Comparisons",
    "View comparisons from a finding. Starting an experiment requires separate authorization.",
  ],
  [
    "analyst",
    "Analyst Dispatch",
    "Prepare investigations from a finding. Sending evidence to an Analyst requires separate authorization.",
  ],
  [
    "apply",
    "Repair Authorization",
    "An operator applies the repair outside Workbench on a registered, stopped test instance. Open the comparison to see the latest recheck.",
  ],
] as const;

/** Show recorded SDK activity and diagnostics for the configured deployment. */
export function SettingsPage() {
  const status = useQuery({
    queryKey: ["health"],
    queryFn: ({ signal }) => readJournal("health", health, signal),
  });
  const { capabilities, deployment } = useSettings();
  const registered = deployment?.capture_sources;
  const profile = registered?.backend_profile;

  return (
    <main className="workbench-page">
      <header className="workbench-header">
        <h1>Settings</h1>
      </header>
      <div className="workbench-body settings-grid">
        <section className="surface settings-section">
          <div className="section-head">
            <h2>
              <Cable aria-hidden="true" size={18} /> SDK Activity
            </h2>
          </div>
          <div className="section-body detail-stack">
            <p className="font-semibold text-accent">SDK connection verified</p>
            {capabilities.isPending && (
              <Loading>Loading registered sources…</Loading>
            )}
            {capabilities.isError && <ReadError error={capabilities.error} />}
            {registered && (
              <dl className="sdk-connections">
                <div>
                  <dt>Memory Backend</dt>
                  <dd data-connected={registered.backend_connection_confirmed}>
                    {registered.backend_connection_confirmed
                      ? "Connection confirmed"
                      : "Connection unconfirmed"}
                  </dd>
                  <dd className="sdk-connection-source">
                    {profile && (
                      <span>
                        {profile.adapter} {profile.version}
                      </span>
                    )}
                    <code>{registered.backend_source_id}</code>
                  </dd>
                </div>
                <div>
                  <dt>Agent Execution</dt>
                  <dd
                    data-connected={registered.execution_connection_confirmed}
                  >
                    {registered.execution_connection_confirmed
                      ? "Connection confirmed"
                      : "Connection unconfirmed"}
                  </dd>
                  <dd className="sdk-connection-source">
                    <code>{registered.execution_source_id}</code>
                  </dd>
                </div>
              </dl>
            )}
            {registered && (
              <>
                <CaptureCoverage
                  label="Backend Capture"
                  source={registered.backend_source_id}
                />
                <CaptureCoverage
                  label="Execution Capture"
                  source={registered.execution_source_id}
                />
              </>
            )}
            <SdkExamplesPanel />
          </div>
        </section>
        <ModelsAndBudget />
        <section
          className="surface settings-section settings-diagnostics"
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
                <dd className={status.isSuccess ? "text-accent" : "text-muted"}>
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
      </div>
    </main>
  );
}
