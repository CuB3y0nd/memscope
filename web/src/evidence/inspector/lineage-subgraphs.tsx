import {
  capturedEvent,
  capturedMemory,
} from "../../journal/evidence/references";
import type { RunEvidence } from "../../journal/evidence/run";
import type { CapturedText } from "../../journal/evidence/schema";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { EvidenceLink } from "../links";
import { useObservation } from "../observation";
import { taskInputPreview } from "../task-input";
import { LineageBranch, type LineageTarget } from "./lineage-branch";
import { LineageCanvas } from "./lineage-canvas";
import { useLineageTask } from "./lineage-task";

function Fragment({ value }: { value: CapturedText }) {
  if (value.status === "available" || value.status === "truncated") {
    return (
      <p className="line-clamp-4 wrap-anywhere">
        {value.text || "Empty."}
        {value.status === "truncated" && (
          <span className="text-muted"> (truncated)</span>
        )}
      </p>
    );
  }
  return <Unknown>Content was not available.</Unknown>;
}

function ExtractionGraph({
  target,
}: {
  target: Extract<LineageTarget, { kind: "extraction" }>;
}) {
  const observation = useObservation(target.source, target.event);
  if (observation.isPending)
    return <Loading>Loading extraction evidence…</Loading>;
  if (observation.isError) return <ReadError error={observation.error} />;
  const payload = observation.data.observation.payload;
  if (payload.kind !== "operation" || payload.name !== "extract")
    return <Unknown>Extraction evidence is unavailable.</Unknown>;

  const inputs = [
    { title: "Conversation input", value: payload.inputs.new_messages },
    { title: "Recent messages", value: payload.inputs.recent_messages },
    { title: "Existing memories", value: payload.inputs.existing_memories },
  ];
  const writes = observation.data.operation_writes;
  const selected = writes?.writes.find(
    ({ version_id }) => version_id === target.version,
  );
  const other =
    writes?.writes.filter(({ version_id }) => version_id !== target.version) ??
    [];
  const displayed = selected
    ? [selected, ...other.slice(0, 1)]
    : other.slice(0, 2);
  return (
    <div className="lineage-subgraph">
      <section
        className="lineage-node"
        data-node="inputs"
        data-kind="extraction"
        aria-label="Extraction inputs"
      >
        <h4>Extraction Inputs</h4>
        {inputs
          .filter(
            ({ value }) =>
              value.status !== "not_captured" &&
              (value.status !== "available" || value.text),
          )
          .map(({ title, value }) => (
            <div key={title} className="lineage-fragment">
              <strong>{title}</strong>
              <Fragment value={value} />
            </div>
          ))}
        {inputs.every(
          ({ value }) =>
            value.status === "not_captured" ||
            (value.status === "available" && !value.text),
        ) && <Unknown>No input text was captured.</Unknown>}
      </section>
      <section
        className="lineage-node"
        data-node="extraction"
        data-kind="extraction"
        data-from-extraction="inputs"
      >
        <h4>Extraction Call</h4>
        <EvidenceLink reference={capturedEvent(target.source, target.event)}>
          Open source extraction
        </EvidenceLink>
      </section>
      {writes && writes.writes.length > 0 ? (
        <ul
          className="lineage-writes"
          aria-label="Confirmed writes"
          data-node="confirmed-writes"
          data-from-extraction="extraction"
        >
          {displayed.map((write) => (
            <li
              key={write.version_id}
              className="lineage-node"
              data-kind={
                write.version_id === target.version ? "selected" : "extraction"
              }
            >
              <strong>
                {write.version_id === target.version
                  ? "Selected write"
                  : "Also written"}
              </strong>
              <p className="line-clamp-3 wrap-anywhere">
                {write.text ?? "Memory text unavailable."}
              </p>
              <EvidenceLink reference={capturedMemory(write.version_id)}>
                Lineage Graph
              </EvidenceLink>
            </li>
          ))}
        </ul>
      ) : (
        <Unknown>No confirmed writes are linked to this extraction.</Unknown>
      )}
      {writes &&
        (writes.truncated || writes.writes.length > displayed.length) && (
          <p className="text-xs text-muted">
            Open the extraction to inspect more writes.
          </p>
        )}
    </div>
  );
}

type RecallTarget = Extract<LineageTarget, { kind: "recall" }>;

function requestRecalls(
  context: RunEvidence["contexts"][number],
  version: string,
): RecallTarget[] {
  const recalls = new Map<string, RecallTarget>();
  for (const memory of context.memories) {
    for (const origin of memory.sources) {
      if (!origin) continue;
      const key = JSON.stringify([origin.source_id, origin.event_id]);
      let recall = recalls.get(key);
      if (!recall) {
        recall = {
          kind: "recall",
          source: origin.source_id,
          event: origin.event_id,
          submitted: [],
          selected: [],
        };
        recalls.set(key, recall);
      }
      if (!recall.submitted.includes(origin.position))
        recall.submitted.push(origin.position);
      if (
        origin.version_id === version &&
        !recall.selected.includes(origin.position)
      )
        recall.selected.push(origin.position);
    }
  }
  return [...recalls.values()].filter(({ selected }) => selected.length > 0);
}

function RequestGraph({
  target,
}: {
  target: Extract<LineageTarget, { kind: "request" }>;
}) {
  const task = useLineageTask(target.source, target.run);
  if (task.isPending) return <Loading>Loading the recorded request…</Loading>;
  if (task.isError) return <ReadError error={task.error} />;
  const context = task.data.contexts.find(
    (item) => item.event_id === target.event,
  );
  if (!context)
    return (
      <Unknown>
        The exact model request is outside the available task evidence.
      </Unknown>
    );
  const recalls = requestRecalls(context, target.version);
  const fragments = context.memories.filter(({ sources }) =>
    sources.some((origin) => origin?.version_id === target.version),
  );
  const question = task.data.start
    ? taskInputPreview(task.data.start.input)
    : undefined;
  const answer = task.data.result;
  return (
    <div className="lineage-subgraph">
      {question && <p className="lineage-task-question">{question}</p>}
      {recalls.length > 0 && (
        <section className="lineage-node" data-node="recalls" data-kind="use">
          <h4>Verified Recall Positions</h4>
          {recalls.slice(0, 4).map((recall) => (
            <div
              key={JSON.stringify([recall.source, recall.event])}
              className="lineage-fragment"
            >
              <EvidenceLink
                reference={capturedEvent(recall.source, recall.event)}
              >
                {recall.selected
                  .map((position) => `Recall #${String(position + 1)}`)
                  .join(", ")}
              </EvidenceLink>
              <LineageBranch
                target={recall}
                label="Explore recalled candidates"
              />
            </div>
          ))}
          {recalls.length > 4 && (
            <p className="text-xs text-muted">
              Open the model input to inspect more links.
            </p>
          )}
        </section>
      )}
      <section
        className="lineage-node"
        data-node="model-input"
        data-kind="selected"
        data-from-use={recalls.length > 0 ? "recalls" : undefined}
      >
        <h4>Submitted Model Input</h4>
        {fragments.slice(0, 4).map(({ injected }, index) => (
          <Fragment key={index} value={injected} />
        ))}
        {fragments.length === 0 && (
          <Unknown>The exact injected fragment is unavailable.</Unknown>
        )}
        <EvidenceLink reference={capturedEvent(target.source, target.event)}>
          Open submitted context
        </EvidenceLink>
      </section>
      {answer && (
        <section
          className="lineage-node"
          data-kind="use"
          aria-label="Recorded task result"
        >
          <h4>Recorded Task Result</h4>
          {typeof answer.output === "string" && (
            <p className="line-clamp-4 wrap-anywhere whitespace-pre-wrap">
              {answer.output}
            </p>
          )}
          <EvidenceLink
            reference={capturedEvent(target.source, answer.event_id)}
          >
            Open recorded answer
          </EvidenceLink>
        </section>
      )}
    </div>
  );
}

function RecallGraph({ target }: { target: RecallTarget }) {
  const recall = useObservation(target.source, target.event);
  if (recall.isPending) return <Loading>Loading the native recall…</Loading>;
  if (recall.isError) return <ReadError error={recall.error} />;
  const payload = recall.data.observation.payload;
  if (payload.kind !== "retrieval")
    return <Unknown>Native recall evidence is unavailable.</Unknown>;
  return (
    <div className="lineage-subgraph">
      <section className="lineage-node" data-node="recall" data-kind="use">
        <h4>Native Recall</h4>
        <p>{payload.query}</p>
        <EvidenceLink reference={capturedEvent(target.source, target.event)}>
          Open native recall
        </EvidenceLink>
      </section>
      <ol
        className="lineage-recall-slots"
        aria-label="Returned candidates"
        data-node="candidates"
        data-from-use="recall"
      >
        {payload.hits.map((hit, index) => {
          const version = recall.data.recall_versions[index];
          return (
            <li
              key={index}
              className="lineage-node"
              data-kind={target.selected.includes(index) ? "selected" : "use"}
            >
              <div className="lineage-slot-label">
                <strong>Position {index + 1}</strong>
                {target.submitted.includes(index) && (
                  <span>Sent to this model</span>
                )}
              </div>
              <p className="line-clamp-3 wrap-anywhere">{hit.text}</p>
              {version && (
                <EvidenceLink reference={capturedMemory(version)}>
                  Lineage Graph
                </EvidenceLink>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

/** Render a deeper graph from the authorized Journal projection for its exact node. */
export function LineageSubgraph({ target }: { target: LineageTarget }) {
  return (
    <LineageCanvas>
      {target.kind === "extraction" && <ExtractionGraph target={target} />}
      {target.kind === "request" && <RequestGraph target={target} />}
      {target.kind === "recall" && <RecallGraph target={target} />}
    </LineageCanvas>
  );
}
