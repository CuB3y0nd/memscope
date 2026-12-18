import { lazy, Suspense, useState } from "react";
import { Loading } from "../../ui/status";

const Command = lazy(async () => ({
  default: (await import("../../setup/integration/snippet")).SetupSnippet,
}));

/** Keep durable job identity inside owner commands for this exact pending request. */
export function OwnerReview({ job }: { job: string }) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="content-field"
      onToggle={(event) => {
        setOpen(event.currentTarget.open);
      }}
    >
      <summary>How to complete the review</summary>
      {open && (
        <div className="content-part detail-stack">
          <p>
            On a trusted terminal connected to this Journal, the owner can open
            the request for an independent reviewer.
          </p>
          <Suspense fallback={<Loading>Loading commands…</Loading>}>
            <Command
              language="bash"
              label="pending review command"
              source={`memscope check pending --job-id ${job}`}
            />
            <p>
              After review, submit the reviewer’s decisions and matching request
              digest in <code>decisions.json</code>.
            </p>
            <Command
              language="bash"
              label="verified decisions command"
              source={`memscope check verify decisions.json --job-id ${job}`}
            />
          </Suspense>
          <p className="text-sm text-muted">
            This panel updates when the result is recorded. Registration alone
            does not start a model.
          </p>
        </div>
      )}
    </details>
  );
}
