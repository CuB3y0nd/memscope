import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import { RunEvidenceNote } from "../../src/features/runs/run-evidence-note";
import type { RunEvidence } from "../../src/features/runs/schema";

const search = {
  source_id: "backend",
  event_id: "search",
  query: "Find the original location",
  hits: [{ native_id: "record", text: "Room 302", version_id: "version" }],
};

const context: NonNullable<RunEvidence["context"]> = {
  event_id: "context",
  fragment: "Room 302",
  retrieval: {
    source_id: search.source_id,
    event_id: search.event_id,
    position: 0,
    version_id: "version",
  },
};

const complete: RunEvidence = {
  source_id: "execution",
  run_id: "run",
  session_id: "session",
  start: {
    event_id: "start",
    input: { status: "available", text: "Which room?" },
  },
  recalls: { searches: [search], truncated: false },
  context,
  result: {
    event_id: "result",
    outcome: "completed",
    model: null,
    output: null,
  },
};

function render(run: RunEvidence) {
  return renderToStaticMarkup(<RunEvidenceNote run={run} />);
}

test("distinguishes an absent search from a recorded empty response", () => {
  expect(
    render({ ...complete, recalls: { searches: [], truncated: false } }),
  ).toContain("Search evidence is missing");
  const output = render({
    ...complete,
    recalls: { searches: [{ ...search, hits: [] }], truncated: true },
  });
  expect(output).toContain("The searches shown returned zero memories.");
  expect(output).toContain('href="#/timeline/backend/search"');
});

test("distinguishes a missing model request from an unverified memory source", () => {
  expect(render({ ...complete, context: null })).toContain(
    "The model request is missing",
  );
  const output = render({
    ...complete,
    context: { ...context, retrieval: null },
  });
  expect(output).toContain("unverified recall source");
  expect(output).toContain('href="#/timeline/execution/context"');
});

test("opens the recall when the submitted fragment has no verified write", () => {
  const output = render({
    ...complete,
    context: {
      ...context,
      retrieval: {
        source_id: "backend",
        event_id: "search",
        position: 0,
        version_id: null,
      },
    },
  });
  expect(output).toContain("Its original write remains unverified.");
  expect(output).toContain('href="#/timeline/backend/search"');
});

test("keeps a partial context ahead of a missing result", () => {
  const output = render({
    ...complete,
    context: {
      ...context,
      fragment: null,
      retrieval: null,
      contents: [
        {
          field: "model_context",
          byte_length: "10",
          chunks: 2,
          received: 1,
          status: "partial",
        },
      ],
    },
    result: null,
  });
  expect(output).toContain("model request is incomplete or unavailable");
  expect(output).toContain('href="#/timeline/execution/context"');
});

test("keeps a terminal outcome without optional output out of the gap note", () => {
  expect(render(complete)).toBe("");
  expect(render({ ...complete, result: null })).toContain(
    "The task outcome is missing",
  );
});
