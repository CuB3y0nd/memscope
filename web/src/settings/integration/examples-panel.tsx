import { Disclosure } from "../../ui/disclosure";
import { lazy, Suspense, useState } from "react";
import { Loading } from "../../ui/status";

const SdkExamples = lazy(async () => ({
  default: (await import("./examples")).SdkExamples,
}));

/** Keep the integration examples accessible after the initial connection. */
export function SdkExamplesPanel() {
  const [opened, setOpened] = useState(false);

  return (
    <Disclosure
      className="content-field"
      onOpenChange={(open) => {
        if (open) setOpened(true);
      }}
      label="SDK examples"
    >
      {opened && (
        <Suspense fallback={<Loading>Loading SDK examples…</Loading>}>
          <SdkExamples />
        </Suspense>
      )}
    </Disclosure>
  );
}
