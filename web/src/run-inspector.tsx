import { z } from "zod";
import { EventLink, VersionLink } from "./links";

export const decision = z.object({
  eligible: z.boolean(),
  reason: z.enum(["included_in_plan", "outside_plan"]),
});

export const runEvidence = z.object({
  source_id: z.string(),
  run_id: z.string(),
  session_id: z.string(),
  context: z
    .object({
      event_id: z.string(),
      fragment: z.string().nullable(),
      retrieval: z
        .object({
          event_id: z.string(),
          position: z.int().nonnegative(),
          version_id: z.string().nullable(),
        })
        .nullable(),
    })
    .nullable(),
  result: z
    .object({
      event_id: z.string(),
      model: z.string(),
      decision,
    })
    .nullable(),
});

export type RunEvidence = z.infer<typeof runEvidence>;

export function RunInspector({ run }: { run: RunEvidence }) {
  const { context, result } = run;
  const retrieval = context?.retrieval;
  return (
    <>
      <div className="entry">
        <dl className="evidence">
          <div>
            <dt>Run ID</dt>
            <dd>
              <code>{run.run_id}</code>
            </dd>
          </div>
          <div>
            <dt>Source</dt>
            <dd>{run.source_id}</dd>
          </div>
          <div>
            <dt>Session</dt>
            <dd>
              <code>{run.session_id}</code>
            </dd>
          </div>
        </dl>
      </div>
      <section className="entry">
        <h2>Context sent to the model</h2>
        {context?.fragment ? (
          <>
            <p className="memory-text">{context.fragment}</p>
            {retrieval ? (
              <dl className="evidence">
                <div>
                  <dt>Recall</dt>
                  <dd>
                    <EventLink source={run.source_id} id={retrieval.event_id}>
                      Open recall · result {retrieval.position + 1}
                    </EventLink>
                  </dd>
                </div>
                <div>
                  <dt>Version</dt>
                  <dd>
                    {retrieval.version_id ? (
                      <VersionLink id={retrieval.version_id}>
                        Open observed version
                      </VersionLink>
                    ) : (
                      "Original version unverified"
                    )}
                  </dd>
                </div>
              </dl>
            ) : (
              <p role="status">The source of this fragment is unverified.</p>
            )}
          </>
        ) : (
          <p role="status">No context fragment was captured.</p>
        )}
      </section>
      <section className="entry">
        <h2>Model decision</h2>
        {result ? (
          <>
            <p className="memory-text">
              {result.decision.eligible
                ? "Eligible for priority support"
                : "Ineligible for priority support"}
            </p>
            <dl className="evidence">
              <div>
                <dt>Recorded reason</dt>
                <dd>
                  {result.decision.reason === "included_in_plan"
                    ? "Included in plan"
                    : "Outside plan"}
                </dd>
              </div>
              <div>
                <dt>Model</dt>
                <dd>{result.model}</dd>
              </div>
            </dl>
          </>
        ) : (
          <p role="status">No model decision was captured.</p>
        )}
      </section>
    </>
  );
}
