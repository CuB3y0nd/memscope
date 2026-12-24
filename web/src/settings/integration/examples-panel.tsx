import { DetailDialog } from "../../ui/detail-dialog";
import { lazy, Suspense } from "react";

const SdkExamples = lazy(async () => ({
  default: (await import("./examples")).SdkExamples,
}));

/** Keep the integration examples accessible after the initial connection. */
export function SdkExamplesPanel() {
  return (
    <DetailDialog title="SDK Examples">
      <Suspense fallback={null}>
        <SdkExamples />
      </Suspense>
    </DetailDialog>
  );
}
