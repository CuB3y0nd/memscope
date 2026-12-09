import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import { RunRecalls } from "../../src/features/runs/run-recalls";

test("shows distinct native identities for equal text without verified versions", () => {
  const markup = renderToStaticMarkup(
    <RunRecalls
      evidence={{
        searches: [
          {
            source_id: "backend",
            event_id: "search",
            query: "Find the original location",
            hits: [
              { native_id: "record-a", text: "Same text", version_id: null },
              { native_id: "record-b", text: "Same text", version_id: null },
            ],
          },
        ],
        truncated: false,
      }}
      source="execution"
      context={{
        event_id: "context",
        fragment: "Same text",
        retrieval: {
          source_id: "backend",
          event_id: "search",
          position: 1,
          version_id: null,
        },
      }}
    />,
  );
  expect(markup).toContain("<code>record-a</code>");
  expect(markup).toContain("<code>record-b</code>");
  expect(markup.indexOf("record-a")).toBeLessThan(markup.indexOf("record-b"));
  expect(markup.match(/Same text/g)).toHaveLength(2);
  expect(markup.match(/Sent to the model/g)).toHaveLength(1);
  expect(markup).toContain(
    'href="#/timeline/execution/context">Sent to the model',
  );
  expect(markup.indexOf("record-b")).toBeLessThan(
    markup.indexOf("Sent to the model"),
  );
});
