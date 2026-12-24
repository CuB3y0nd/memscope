import { useQuery } from "@tanstack/react-query";
import { readJournal } from "../journal/client";
import {
  health,
  type CaptureSources,
  type Settings,
} from "../journal/settings";
import { ReadError } from "../ui/status";
import { CaptureCoverage } from "./capture-coverage";
import { SdkExamplesPanel } from "./integration/examples-panel";
import { ModelsAndBudget } from "./operations/models-and-budget";
import { SettingsSection } from "./section";
import { SettingsState } from "./state";

/** Render the connected deployment's settings from its authorized capabilities. */
export function SettingsPage({ deployment }: { deployment: Settings }) {
  return (
    <main className="workbench-page">
      <header className="workbench-header">
        <h1>Settings</h1>
      </header>
      <div className="workbench-body settings-layout">
        <ModelsAndBudget />
        <SdkConnection sources={deployment.capture_sources} />
        <Diagnostics repairAllowed={deployment.apply === "available"} />
      </div>
    </main>
  );
}

function SdkConnection({ sources }: { sources: CaptureSources }) {
  const backend = sources.backend_profile
    ? `${sources.backend_profile.adapter} ${sources.backend_profile.version}`
    : "Memory reads and writes";
  return (
    <SettingsSection
      id="sdk-connection"
      title="SDK Connection"
      description="See which parts of your application have reached MemScope."
      action={<SdkExamplesPanel />}
    >
      <SourceRow
        label="Memory Backend"
        description={backend}
        confirmed={sources.backend_connection_confirmed}
        source={sources.backend_source_id}
      />
      <SourceRow
        label="Agent Execution"
        description="Tasks and model requests"
        confirmed={sources.execution_connection_confirmed}
        source={sources.execution_source_id}
      />
    </SettingsSection>
  );
}

function SourceRow({
  label,
  description,
  confirmed,
  source,
}: {
  label: string;
  description: string;
  confirmed: boolean;
  source: string;
}) {
  return (
    <div className="settings-panel-row">
      <div>
        <h3>{label}</h3>
        <p>{description}</p>
      </div>
      <div className="settings-source-state">
        <SettingsState positive={confirmed}>
          {confirmed ? "Connection confirmed" : "No connection yet"}
        </SettingsState>
        <CaptureCoverage label={label} source={source} />
      </div>
    </div>
  );
}

function Diagnostics({ repairAllowed }: { repairAllowed: boolean }) {
  const storage = useQuery({
    queryKey: ["health"],
    queryFn: ({ signal }) => readJournal("health", health, signal),
  });
  return (
    <SettingsSection
      id="diagnostics"
      title="Diagnostics"
      description="Storage health and permission to approve repairs from Workbench."
    >
      <dl>
        <div className="settings-panel-row">
          <dt>Storage</dt>
          <dd>
            <SettingsState positive={storage.isSuccess}>
              {storage.isSuccess
                ? "Reachable"
                : storage.isError
                  ? "Unverified"
                  : "Checking"}
            </SettingsState>
          </dd>
        </div>
        <div className="settings-panel-row">
          <dt>Repair Approval</dt>
          <dd>
            <SettingsState positive={repairAllowed}>
              {repairAllowed ? "Enabled in Workbench" : "Local operator only"}
            </SettingsState>
          </dd>
        </div>
      </dl>
      {storage.isError && (
        <div className="section-body">
          <ReadError error={storage.error} />
        </div>
      )}
    </SettingsSection>
  );
}
