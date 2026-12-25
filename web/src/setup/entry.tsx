import { Navigate } from "@tanstack/react-router";
import { lazy, Suspense } from "react";
import { useSettings } from "../journal/use-settings";
import { Loading, ReadError } from "../ui/status";
import { Setup } from "./setup";

const ConnectSdk = lazy(async () => ({
  default: (await import("./integration/guide")).ConnectSdk,
}));

/** Keep Operations available before the first SDK connection. */
export function SetupEntry() {
  return <Setup />;
}

/** Provide a directly reloadable guide until a connection is confirmed. */
export function SetupGuideEntry() {
  return <SetupGate />;
}

function SetupGate() {
  const { capabilities, deployment } = useSettings();
  const sources = deployment?.capture_sources;

  if (capabilities.isError) {
    return (
      <main className="setup detail-stack">
        <h1>Setup</h1>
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
      <main className="setup">
        <Loading>Checking SDK connection…</Loading>
      </main>
    );
  if (
    sources.backend_connection_confirmed ||
    sources.execution_connection_confirmed
  )
    return <Navigate to="/setup" replace />;

  return (
    <Suspense
      fallback={
        <main className="setup">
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
