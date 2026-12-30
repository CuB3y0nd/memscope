import { Disclosure } from "../../ui/disclosure";
import type { RunEvidence } from "../../journal/evidence/run";
import type { TaskResult } from "../../journal/evidence/schema";
import {
  capturedEvent,
  capturedMemory,
} from "../../journal/evidence/references";
import { Unknown } from "../../ui/status";
import {
  CapturedValue,
  ContentFields,
  RecordedText,
  RequestedModel,
} from "./content";
import { TaskInput } from "./task-input";
import { EvidenceLink } from "../links";
import { EvidenceTrail } from "../trail";
import { RunCheckButton } from "../../checks/run/selection";
import { NativeRecall } from "./run/recall";

/** Inspect the recorded task phases without implying cause or completeness. */
export function RunDetail({ run }: { run: RunEvidence }) {
  const [backend, execution] = run.coverage.sources;
  const sources = [
    { label: "Backend capture", coverage: backend },
    { label: "Execution capture", coverage: execution },
  ];
  const source = run.source_id;
  const { date, instant, timezone } = run.start?.business_time ?? {};
  const held =
    run.result?.outcome === "completed" && isProtectionHold(run.result.output);
  return (
    <div className="detail-stack">
      <section>
        <h4>Task started</h4>
        {run.start === null ? (
          <Unknown>Task start was not observed.</Unknown>
        ) : (
          <>
            <TaskInput value={run.start.input} />
            {date && (
              <p>
                Business reference date <time dateTime={date}>{date}</time>
                {!instant && timezone && ` (${timezone})`}
              </p>
            )}
            {instant && (
              <p>
                Business reference time{" "}
                <time dateTime={instant}>{instant}</time>
                {timezone && ` (${timezone})`}
              </p>
            )}
            <EvidenceLink reference={capturedEvent(source, run.start.event_id)}>
              Open task start event
            </EvidenceLink>
          </>
        )}
      </section>
      <NativeRecall run={run} />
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
              <RequestedModel name={context.model} />
              {context.mapping_coverage === "complete" && (
                <p className="text-muted">
                  The capture source reports a complete memory mapping.
                </p>
              )}
              {context.memories.length === 0 &&
                context.mapping_coverage !== "complete" && (
                  <Unknown>
                    No verified recall mapping is available for this request.
                  </Unknown>
                )}
              {context.memories.length > 0 &&
                context.mapping_coverage !== "complete" && (
                  <p className="text-muted">
                    {context.mapping_coverage === "partial"
                      ? "Some memory sources were mapped."
                      : "Mapping coverage is unknown."}
                  </p>
                )}
              {context.memories.map((memory, memoryIndex) => (
                <div key={memoryIndex} className="detail-stack">
                  <CapturedValue value={memory.injected} />
                  {memory.sources.map((origin, originIndex) =>
                    origin ? (
                      <div
                        key={originIndex}
                        className="relation"
                        role="group"
                        aria-label="Verified recall-to-context relation"
                      >
                        <EvidenceTrail
                          label="How this memory reached the model"
                          steps={[
                            ...(origin.version_id
                              ? [
                                  {
                                    label: "Open submitted version",
                                    reference: capturedMemory(
                                      origin.version_id,
                                    ),
                                  },
                                ]
                              : []),
                            {
                              label: `Recall position ${String(origin.position + 1)}`,
                              reference: capturedEvent(
                                origin.source_id,
                                origin.event_id,
                              ),
                            },
                            { label: "Sent to the model", state: "selected" },
                          ]}
                        />
                      </div>
                    ) : (
                      <Unknown key={originIndex}>
                        A reported source is unresolved at this position.
                      </Unknown>
                    ),
                  )}
                </div>
              ))}
              <EvidenceLink reference={capturedEvent(source, context.event_id)}>
                Open submitted context
              </EvidenceLink>
              <Disclosure label="Model request and response">
                <h5>Request</h5>
                <CapturedValue value={context.request} />
                <h5>Response</h5>
                <CapturedValue value={context.response} />
              </Disclosure>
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
      {run.tools.length > 0 && (
        <section>
          <h4>Tool calls</h4>
          <ul className="reference-list">
            {run.tools.map((tool) => (
              <li key={tool.event_id}>
                <EvidenceLink reference={capturedEvent(source, tool.event_id)}>
                  {tool.tool_name}
                </EvidenceLink>
                <span className="text-muted">{tool.status}</span>
                {tool.contents?.length ? (
                  <ContentFields
                    source={source}
                    event={tool.event_id}
                    fields={tool.contents}
                  />
                ) : (
                  <CapturedValue value={tool.output} />
                )}
              </li>
            ))}
          </ul>
          {run.tools_truncated && (
            <Unknown>Older tool calls are outside this view.</Unknown>
          )}
        </section>
      )}
      <section className="detail-stack">
        <h4 className="mb-0">Task result</h4>
        {run.result === null ? (
          <Unknown>The task outcome was not observed.</Unknown>
        ) : (
          <>
            {held ? (
              <p>Reply paused by memory protection.</p>
            ) : (
              <>
                <p>
                  Observed outcome <strong>{run.result.outcome}</strong>
                </p>
                <RecordedText
                  text={
                    typeof run.result.output === "string" ||
                    run.result.output === null
                      ? run.result.output
                      : JSON.stringify(run.result.output, null, 2)
                  }
                />
              </>
            )}
            <div className="flex min-w-0 flex-wrap items-center gap-x-4 gap-y-2">
              <EvidenceLink
                reference={capturedEvent(source, run.result.event_id)}
              >
                Open task result event
              </EvidenceLink>
              <RunCheckButton
                entry={{
                  subject: { source_id: source, event_id: run.result.event_id },
                  kind: "task_result",
                }}
              />
            </div>
            <ContentFields
              source={source}
              event={run.result.event_id}
              fields={run.result.contents}
            />
          </>
        )}
      </section>
      <section>
        <h4>Capture coverage</h4>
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
    </div>
  );
}

function isProtectionHold(output: TaskResult["output"]): boolean {
  return (
    typeof output === "object" &&
    output !== null &&
    "status" in output &&
    Object.keys(output).length === 1 &&
    (output.status === "memory_review_waiting" ||
      output.status === "memory_review_pending" ||
      output.status === "memory_review_unavailable")
  );
}
