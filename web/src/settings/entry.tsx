import { Navigate } from "@tanstack/react-router";
import { lazy, Suspense } from "react";
import { useSettings } from "../journal/use-settings";
import { Loading, ReadError } from "../ui/status";
import { SettingsPage } from "./settings-page";

const ConnectSdk = lazy(async () => ({
  default: (await import("./integration/guide")).ConnectSdk,
}));

/** Open the connection guide until a registered source reaches the Journal. */
export function SettingsEntry() {
  return <SettingsGate guide={false} />;
}

/** Provide a directly reloadable guide until a connection is confirmed. */
export function ConnectionGuideEntry() {
  return <SettingsGate guide />;
}

function SettingsGate({ guide }: { guide: boolean }) {
  const { capabilities, deployment } = useSettings();
  const sources = deployment?.capture_sources;

  if (capabilities.isError) {
    return (
      <main className="settings-page detail-stack">
        <h1>Settings</h1>
        <ReadError error={capabilities.error} />
        <button
          className="button self-start"
          type="button"
          onClick={() => {
            void capabilities.refetch();
          }}
        >
          Try again
        </button>
      </main>
    );
  }
  if (!sources)
    return (
      <main className="settings-page">
        <Loading>Checking SDK connection…</Loading>
      </main>
    );
  if (
    sources.backend_connection_confirmed ||
    sources.execution_connection_confirmed
  )
    return guide ? <Navigate to="/settings" replace /> : <SettingsPage />;
  if (!guide) return <Navigate to="/settings/connect" replace />;

  return (
    <Suspense
      fallback={
        <main className="settings-page">
          <Loading>Loading SDK guide…</Loading>
        </main>
      }
    >
      <ConnectSdk
        checking={capabilities.isFetching}
        refresh={() => {
          void capabilities.refetch();
        }}
      />
    </Suspense>
  );
}
