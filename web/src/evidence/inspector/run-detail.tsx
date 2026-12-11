import type { RunEvidence } from "../../journal/evidence/run";
import {
  capturedEvent,
  capturedMemory,
} from "../../journal/evidence/references";
import { Unknown } from "../../ui/status";
import { CapturedValue, ContentFields, RecordedText } from "./content";
import { EvidenceLink } from "../links";

/** Inspect the recorded task phases without implying cause or completeness. */
export function RunDetail({ run }: { run: RunEvidence }) {
  const [backend, execution] = run.coverage.sources;
  const sources = [
    { label: "Backend capture", coverage: backend },
    { label: "Execution capture", coverage: execution },
  ];
  const source = run.source_id;
  return (
    <div className="detail-stack">
      <section>
        <h3>Recorded run</h3>
        <dl className="details" aria-label="Capture coverage">
          {sources.map(({ label, coverage }) => (
            <div key={coverage.source_id}>
              <dt>{label}</dt>
              <dd>
                {coverage.status === "partial"
                  ? "Known capture gaps"
                  : coverage.gaps.length > 0
                    ? "Delivery could not be confirmed"
                    : "Capture completeness unverified"}
              </dd>
            </div>
          ))}
        </dl>
      </section>
      <section>
        <h4>Task started</h4>
        {run.start === null ? (
          <Unknown>Task start was not observed.</Unknown>
        ) : (
          <>
            <CapturedValue value={run.start.input} />
            <EvidenceLink reference={capturedEvent(source, run.start.event_id)}>
              Open task start event
            </EvidenceLink>
          </>
        )}
      </section>
      <section aria-label="Native recall">
        <h4>Native recall</h4>
        {run.recalls.searches.length === 0 && (
          <Unknown>
            No native recall observation is available for this run.
          </Unknown>
        )}
        <div className="detail-stack">
          {run.recalls.searches.map((search) => (
            <div key={search.event_id} className="evidence-group">
              <p className="text-muted">Search query</p>
              <RecordedText text={search.query} />
              {search.hits.length === 0 && (
                <p>The backend returned no matches.</p>
              )}
              <ol className="reference-list">
                {search.hits.map((hit, index) => (
                  <li key={index}>
                    <span className="text-muted">Position {index + 1}</span>
                    <p className="wrap-anywhere">{hit.text}</p>
                    {hit.version_id ? (
                      <EvidenceLink reference={capturedMemory(hit.version_id)}>
                        Open observed version
                      </EvidenceLink>
                    ) : (
                      <p className="text-warn">Version unverified.</p>
                    )}
                  </li>
                ))}
              </ol>
              <EvidenceLink
                reference={capturedEvent(search.source_id, search.event_id)}
              >
                Open recall event
              </EvidenceLink>
            </div>
          ))}
        </div>
        {run.recalls.truncated && (
          <Unknown>Older native recalls are outside this view.</Unknown>
        )}
      </section>
      <section>
        <h4>Submitted model context</h4>
        {run.contexts.length === 0 && (
          <Unknown>No model request was observed.</Unknown>
        )}
        <div className="detail-stack">
          {run.contexts.map((context, index) => (
            <div className="evidence-group" key={context.invocation_id}>
              <p className="text-muted" title={context.invocation_id}>
                Recorded request {index + 1}
              </p>
              <RecordedText text={context.fragment} />
              {context.retrieval === null ? (
                <Unknown>
                  No verified recall mapping is available for this request.
                </Unknown>
              ) : (
                <div
                  className="relation"
                  role="group"
                  aria-label="Verified recall-to-context relation"
                >
                  <EvidenceLink
                    reference={capturedEvent(
                      context.retrieval.source_id,
                      context.retrieval.event_id,
                    )}
                  >
                    Recall position {context.retrieval.position + 1}
                  </EvidenceLink>
                  <svg viewBox="0 0 39 14" aria-hidden="true">
                    <path d="M1 7h35m-6-5 6 5-6 5" />
                  </svg>
                  <EvidenceLink
                    reference={capturedEvent(source, context.event_id)}
                  >
                    Open submitted context
                  </EvidenceLink>
                </div>
              )}
              {context.retrieval === null && (
                <EvidenceLink
                  reference={capturedEvent(source, context.event_id)}
                >
                  Open submitted context
                </EvidenceLink>
              )}
              {context.retrieval?.version_id && (
                <EvidenceLink
                  reference={capturedMemory(context.retrieval.version_id)}
                >
                  Open submitted version
                </EvidenceLink>
              )}
              <ContentFields
                source={source}
                event={context.event_id}
                fields={context.contents}
              />
            </div>
          ))}
        </div>
        {run.contexts_truncated && (
          <Unknown>Older model requests are outside this view.</Unknown>
        )}
      </section>
      <section>
        <h4>Task result</h4>
        {run.result === null ? (
          <Unknown>The task outcome was not observed.</Unknown>
        ) : (
          <>
            <p>
              Observed outcome <strong>{run.result.outcome}</strong>
            </p>
            {run.result.model && (
              <p className="text-muted">{run.result.model}</p>
            )}
            <RecordedText
              text={
                run.result.output === null
                  ? null
                  : JSON.stringify(run.result.output, null, 2)
              }
            />
            <EvidenceLink
              reference={capturedEvent(source, run.result.event_id)}
            >
              Open task result event
            </EvidenceLink>
            <ContentFields
              source={source}
              event={run.result.event_id}
              fields={run.result.contents}
            />
          </>
        )}
      </section>
    </div>
  );
}
