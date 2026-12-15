import { lazy, Suspense, useState } from "react";
import { Loading } from "../../ui/status";

const SdkExamples = lazy(async () => ({
  default: (await import("./examples")).SdkExamples,
}));

/** Keep the integration examples accessible after the initial connection. */
export function SdkExamplesPanel() {
  const [opened, setOpened] = useState(false);

  return (
    <details
      className="content-field"
      onToggle={(event) => {
        if (event.currentTarget.open) setOpened(true);
      }}
    >
      <summary>SDK examples</summary>
      {opened && (
        <Suspense fallback={<Loading>Loading SDK examples…</Loading>}>
          <SdkExamples />
        </Suspense>
      )}
    </details>
  );
}
