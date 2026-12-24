import { DetailDialog } from "../../ui/detail-dialog";
import { lazy, Suspense } from "react";
import { Loading } from "../../ui/status";

const SdkExamples = lazy(async () => ({
  default: (await import("./examples")).SdkExamples,
}));

/** Keep the integration examples accessible after the initial connection. */
export function SdkExamplesPanel() {
  return (
    <DetailDialog title="SDK Examples">
      <Suspense fallback={<Loading>Loading SDK examples…</Loading>}>
        <SdkExamples />
      </Suspense>
    </DetailDialog>
  );
}
