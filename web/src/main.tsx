import {
  Fragment,
  StrictMode,
  useEffect,
  useState,
  type FormEvent,
} from "react";
import { createRoot } from "react-dom/client";
import { z } from "zod";
import { readJournal } from "./journal-api";
import { EventLink, VersionLink } from "./links";
import { ObservedHead } from "./observed-head";
import { RunInspector, runEvidence, type RunEvidence } from "./run-inspector";
import {
  EventCard,
  TimelineFeed,
  parseEvent,
  parseEventPage,
  timelinePath,
  type Event,
} from "./timeline";
import type { JournalPage } from "./use-journal-pages";
import { VersionUses } from "./version-uses";
import "./style.css";

const version = z.object({
  source_id: z.string(),
  version_id: z.string(),
  native_id: z.string(),
  text: z.string(),
  captured_by: z.string(),
});
type Version = z.infer<typeof version>;
type Page = { view: "memories" | "timeline" | "run"; detail: string[] };
type Data =
  | { kind: "versions"; values: Version[] }
  | { kind: "event"; event: Event }
  | { kind: "timeline"; page: JournalPage<Event> }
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
  let url = memories ? "memories" : timelinePath;
  if (memories && id) url = `memory-versions/${encodeURIComponent(id)}`;
  if (route.view === "timeline" && id && subId)
    url = `events/${encodeURIComponent(id)}/${encodeURIComponent(subId)}`;
  if (route.view === "run") {
    if (!id || !subId) throw new Error("This run reference is incomplete.");
    url = `runs/${encodeURIComponent(id)}/${encodeURIComponent(subId)}`;
  }
  const body = await readJournal(url, token, signal);
  if (route.view === "run")
    return { kind: "run", run: runEvidence.parse(body) };
  if (memories) {
    const values: unknown = id ? [body] : body;
    return { kind: "versions", values: z.array(version).parse(values) };
  }
  if (id && subId) return { kind: "event", event: parseEvent(body) };
  return { kind: "timeline", page: parseEventPage(body) };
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
        {data?.kind === "versions" && data.values.length === 0 && (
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
          {data?.kind === "versions" && detail && data.values[0] && (
            <Fragment key={data.values[0].version_id}>
              <ObservedHead version={data.values[0].version_id} token={token} />
              <VersionUses id={data.values[0].version_id} token={token} />
            </Fragment>
          )}
          {data?.kind === "event" && <EventCard item={data.event} detail />}
          {data?.kind === "timeline" && (
            <TimelineFeed initial={data.page} token={token} />
          )}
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
