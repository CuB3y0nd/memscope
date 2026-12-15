import { Navigate } from "@tanstack/react-router";
import { lazy, Suspense } from "react";
import { useSettings } from "../journal/use-settings";
import { Loading, ReadError } from "../ui/status";
import { Setup } from "./setup";
import { useAppCapture } from "./connection";

const ConnectSdk = lazy(async () => ({
  default: (await import("./guide")).ConnectSdk,
}));

/** Open the connection guide on the first visit to an as-yet unobserved deployment. */
export function SetupEntry() {
  return <SetupGate guide={false} />;
}

/** Provide a directly reloadable guide until a registered app delivers evidence. */
export function SetupGuideEntry() {
  return <SetupGate guide />;
}

function SetupGate({ guide }: { guide: boolean }) {
  const { capabilities, deployment } = useSettings();
  const capture = useAppCapture(deployment?.capture_sources);
  const error = capabilities.error ?? capture.error;

  if (error) {
    return (
      <main className="setup detail-stack">
        <h1>Setup</h1>
        <ReadError error={error} />
        <button
          className="button self-start"
          type="button"
          onClick={() => {
            void (capabilities.isError
              ? capabilities.refetch()
              : capture.refetch());
          }}
        >
          Try again
        </button>
      </main>
    );
  }
  if (!capture.isSuccess)
    return (
      <main className="setup detail-stack">
        <h1>Setup</h1>
        <Loading>Checking for captured application activity…</Loading>
      </main>
    );
  if (capture.data) return guide ? <Navigate to="/setup" replace /> : <Setup />;
  if (!guide) return <Navigate to="/setup/connect" replace />;

  return (
    <Suspense
      fallback={
        <main className="setup">
          <Loading>Loading SDK guide…</Loading>
        </main>
      }
    >
      <ConnectSdk
        checking={capture.isFetching}
        refresh={() => {
          void capture.refetch();
        }}
      />
    </Suspense>
  );
}
