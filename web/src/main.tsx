import { StrictMode, useEffect, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { z } from "zod";
import { EventLink, RunLink, VersionLink } from "./links";
import {
  RunInspector,
  decision,
  runEvidence,
  type RunEvidence,
} from "./run-inspector";
import "./style.css";

const version = z.object({
  source_id: z.string(),
  version_id: z.string(),
  native_id: z.string(),
  text: z.string(),
  captured_by: z.string(),
});
const payload = z.discriminatedUnion("kind", [
  z.object({
    kind: z.literal("mutation"),
    native_id: z.string(),
    text: z.string(),
  }),
  z.object({
    kind: z.literal("retrieval"),
    query: z.string(),
    hits: z.array(
      z.object({
        native_id: z.string(),
        text: z.string(),
      }),
    ),
  }),
  z.object({ kind: z.literal("capture_gap"), dropped: z.number() }),
  z.object({ kind: z.literal("context_use"), run_id: z.string() }),
  z.object({
    kind: z.literal("task_result"),
    run_id: z.string(),
    model: z.string(),
    decision,
  }),
]);
const event = z.object({
  source_id: z.string(),
  position: z.string(),
  received_at: z.string(),
  observation: z.object({
    event_id: z.string(),
    session_id: z.string().nullable(),
    payload,
  }),
  recall_versions: z.array(z.string().nullable()),
});

type Event = z.infer<typeof event>;
type Version = z.infer<typeof version>;
type Page = { view: "memories" | "timeline" | "run"; detail: string[] };
type Data =
  | { kind: "versions"; values: Version[] }
  | { kind: "events"; values: Event[] }
  | { kind: "run"; run: RunEvidence };
type Load = { route?: Page; data?: Data; error?: string };

function page(): Page {
  const [, route, ...detail] = location.hash.split("/");
  if (route === "runs") return { view: "run", detail };
  return { view: route === "timeline" ? "timeline" : "memories", detail };
}

function usePage() {
  const [current, setCurrent] = useState(page);
  useEffect(() => {
    function navigate() {
      setCurrent(page());
    }
    window.addEventListener("hashchange", navigate);
    return () => window.removeEventListener("hashchange", navigate);
  }, []);
  return current;
}

async function fetchData(
  route: Page,
  token: string,
  signal: AbortSignal,
): Promise<Data> {
  const id = route.detail[0];
  const subId = route.detail[1];
  const memories = route.view === "memories";
  let url = memories ? "memories" : "events?include_runs=true";
  if (memories && id) url = `memory-versions/${encodeURIComponent(id)}`;
  if (route.view === "timeline" && id && subId)
    url = `events/${encodeURIComponent(id)}/${encodeURIComponent(subId)}`;
  if (route.view === "run") {
    if (!id || !subId) throw new Error("This run reference is incomplete.");
    url = `runs/${encodeURIComponent(id)}/${encodeURIComponent(subId)}`;
  }
  const response = await fetch(`/v1/${url}`, {
    headers: { Authorization: `Bearer ${token}` },
    signal,
  });
  if (response.status === 401) throw new Error("This read token was rejected.");
  if (response.status === 404)
    throw new Error("The requested record was not found.");
  if (!response.ok) throw new Error("The Journal could not load this view.");
  const body: unknown = await response.json();
  if (route.view === "run")
    return { kind: "run", run: runEvidence.parse(body) };
  const values: unknown = Array.isArray(body) ? body : [body];
  return memories
    ? { kind: "versions", values: z.array(version).parse(values) }
    : { kind: "events", values: z.array(event).parse(values) };
}

function Session({ value }: { value: string | null }) {
  return value && <span className="session">{value}</span>;
}

function MemoryCard({ item, detail }: { item: Version; detail: boolean }) {
  return (
    <article className="entry">
      <div className="entry-heading">
        <strong>Observed memory</strong>
        <span className="source">{item.source_id}</span>
      </div>
      <p className="memory-text">{item.text}</p>
      <dl className="evidence">
        <div>
          <dt>Version</dt>
          <dd>
            {detail ? (
              <code>{item.version_id}</code>
            ) : (
              <VersionLink id={item.version_id}>
                <code>{item.version_id}</code>
              </VersionLink>
            )}
          </dd>
        </div>
        <div>
          <dt>Native ID</dt>
          <dd>
            <code>{item.native_id}</code>
          </dd>
        </div>
        <div>
          <dt>Captured by</dt>
          <dd>
            <EventLink source={item.source_id} id={item.captured_by}>
              Open write event
            </EventLink>
          </dd>
        </div>
      </dl>
    </article>
  );
}

function EventCard({ item, detail }: { item: Event; detail: boolean }) {
  const { payload, event_id: id, session_id: session } = item.observation;
  const label = {
    mutation: "Memory written",
    retrieval: "Memory recalled",
    capture_gap: "Capture gap",
    context_use: "Model context recorded",
    task_result: "Support decision recorded",
  }[payload.kind];
  return (
    <article className={`entry ${payload.kind === "capture_gap" ? "gap" : ""}`}>
      <div className="entry-heading">
        <strong>
          {"run_id" in payload ? (
            <RunLink source={item.source_id} id={payload.run_id}>
              {label}
            </RunLink>
          ) : detail ? (
            label
          ) : (
            <EventLink source={item.source_id} id={id}>
              {label}
            </EventLink>
          )}
        </strong>
        <span className="sequence">
          #{item.position} <time>{item.received_at} UTC</time>
        </span>
      </div>
      <Session value={session} />
      {payload.kind === "mutation" && (
        <>
          <p className="memory-text">{payload.text}</p>
          <VersionLink id={id}>Open observed version</VersionLink>
        </>
      )}
      {payload.kind === "retrieval" && (
        <>
          <p className="memory-text">{payload.query}</p>
          <ol className="hits">
            {payload.hits.map((hit, index) => {
              const linked = item.recall_versions[index];
              return (
                <li key={index}>
                  <div>{hit.text}</div>
                  {linked ? (
                    <VersionLink id={linked}>Open observed version</VersionLink>
                  ) : (
                    <small>Original version unverified</small>
                  )}
                </li>
              );
            })}
          </ol>
          {payload.hits.length === 0 && <p>No memories returned.</p>}
        </>
      )}
      {payload.kind === "capture_gap" && (
        <p>{payload.dropped} observation(s) could not be delivered.</p>
      )}
    </article>
  );
}

function App() {
  const route = usePage();
  const [token, setToken] = useState("");
  const [input, setInput] = useState("");
  const [revision, setRevision] = useState(0);
  const [loaded, setLoad] = useState<Load>({});
  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    fetchData(route, token, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setLoad({ route, data });
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted)
          setLoad({
            route,
            error:
              error instanceof Error
                ? error.message
                : "Could not read the Journal.",
          });
      });
    return () => controller.abort();
  }, [route, token, revision]);
  function access(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoad({});
    setToken(input.trim());
    setRevision((value) => value + 1);
    setInput("");
  }
  const memories = route.view === "memories";
  const title = {
    memories: "Memories",
    timeline: "Timeline",
    run: "Run Inspector",
  }[route.view];
  const detail = route.detail.length > 0;
  const load = loaded.route === route ? loaded : {};
  const data = load.data;
  return (
    <div className="workbench">
      <header className="masthead">
        <div className="brand">MemScope</div>
        <span>Support reference target</span>
      </header>
      <nav aria-label="Workbench">
        <a href="#/memories" aria-current={memories ? "page" : undefined}>
          Memories
        </a>
        <a href="#/timeline" aria-current={!memories ? "page" : undefined}>
          Timeline
        </a>
      </nav>
      <main>
        <div className="page-heading">
          <div>
            <h1>{title}</h1>
            {route.view !== "run" && (
              <p>
                {memories
                  ? "The exact versions recorded by the Journal."
                  : "Recorded writes, recalls, and task evidence."}
              </p>
            )}
          </div>
          {token && (
            <button
              onClick={() => {
                setLoad({});
                setRevision((value) => value + 1);
              }}
            >
              Refresh
            </button>
          )}
        </div>
        {detail && (
          <p>
            <a href={memories ? "#/memories" : "#/timeline"}>
              Back to {memories ? "memories" : "timeline"}
            </a>
          </p>
        )}
        {(!token || load.error) && (
          <form onSubmit={access}>
            <label htmlFor="token">Workbench read token</label>
            <div>
              <input
                id="token"
                type="password"
                autoComplete="off"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                required
              />
              <button type="submit">Open Journal</button>
            </div>
          </form>
        )}
        {load.error && (
          <p className="error" role="alert">
            {load.error}
          </p>
        )}
        {token && !data && !load.error && (
          <p role="status">Loading recorded evidence…</p>
        )}
        {data && data.kind !== "run" && data.values.length === 0 && (
          <p className="empty">
            No evidence recorded yet. Run the support example, then refresh.
          </p>
        )}
        <div className="entries">
          {data?.kind === "run" && <RunInspector run={data.run} />}
          {data?.kind === "versions" &&
            data.values.map((item) => (
              <MemoryCard key={item.version_id} item={item} detail={detail} />
            ))}
          {data?.kind === "events" &&
            data.values.map((item) => (
              <EventCard key={item.position} item={item} detail={detail} />
            ))}
        </div>
      </main>
    </div>
  );
}

const root = document.getElementById("root");
if (!root) throw new Error("Workbench root missing");
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
