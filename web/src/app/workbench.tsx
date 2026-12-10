import { Fragment, useEffect, useState, type SubmitEvent } from "react";
import { MemoryCard } from "../features/memories/memory-card";
import { MemoryCollection } from "../features/memories/memory-collection";
import { ObservedHead } from "../features/memories/observed-head";
import { PreviousVersionDiff } from "../features/memories/version-diff";
import { VersionUses } from "../features/memories/version-uses";
import { RunInspector } from "../features/runs/run-inspector";
import { EventCard } from "../features/timeline/event-card";
import { TimelineFeed } from "../features/timeline/timeline-feed";
import type { JournalReader } from "../journal/client";
import { useReadSession } from "./read-session";
import { fetchData, usePage, type Data, type Page } from "./route";

type Load = { route?: Page; read?: JournalReader; data?: Data; error?: string };

/** Present the local Journal using the current tab's read access. */
export function Workbench() {
  const route = usePage();
  const { read, open, error: accessError } = useReadSession();
  const [input, setInput] = useState("");
  const [revision, setRevision] = useState(0);
  const [loaded, setLoad] = useState<Load>({});
  useEffect(() => {
    if (!read) return;
    const controller = new AbortController();
    fetchData(route, read, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setLoad({ route, read, data });
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted)
          setLoad({
            route,
            read,
            error:
              error instanceof Error
                ? error.message
                : "Could not read the Journal.",
          });
      });
    return () => {
      controller.abort();
    };
  }, [route, read, revision]);
  function access(e: SubmitEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoad({});
    open(input.trim());
    setInput("");
  }
  const memories = route.view === "memories";
  const title = {
    memories: "Memories",
    timeline: "Timeline",
    run: "Run Inspector",
  }[route.view];
  const detail = route.detail.length > 0;
  const load =
    read && loaded.read === read && loaded.route === route ? loaded : {};
  const data = load.data;
  const error = accessError ?? load.error;
  const navLink =
    "border-s-3 border-transparent px-3 py-2.5 text-control no-underline aria-[current=page]:border-link aria-[current=page]:bg-[#dfefef] aria-[current=page]:font-bold aria-[current=page]:text-[#164b49] min-[651px]:mb-1 min-[651px]:block";
  return (
    <div className="mx-auto min-h-screen max-w-[1280px] min-[651px]:grid min-[651px]:grid-cols-[170px_minmax(0,1fr)] min-[651px]:grid-rows-[auto_1fr]">
      <header className="col-span-full flex items-center gap-3 border-b-3 border-[#31837d] bg-masthead px-4 py-3 min-[651px]:gap-6 min-[651px]:px-6">
        <div className="text-xl font-[780] tracking-tight text-white">
          MemScope
        </div>
        <span className="text-sm text-[#c4d7e2]">Memory Journal</span>
      </header>
      <nav
        aria-label="Workbench"
        className="flex border-rule border-b px-2.5 py-1.5 min-[651px]:block min-[651px]:border-r min-[651px]:border-b-0 min-[651px]:p-5"
      >
        <a
          className={navLink}
          href="#/memories"
          aria-current={memories ? "page" : undefined}
        >
          Memories
        </a>
        <a
          className={navLink}
          href="#/timeline"
          aria-current={!memories ? "page" : undefined}
        >
          Timeline
        </a>
      </nav>
      <main className="min-w-0 px-3.5 py-5 min-[651px]:px-[clamp(1rem,4vw,4rem)] min-[651px]:pt-7 min-[651px]:pb-16">
        <div className="flex items-start justify-between gap-4 border-b border-rule pb-4">
          <div>
            <h1 className="text-2xl leading-tight font-bold tracking-tight min-[651px]:text-3xl">
              {title}
            </h1>
          </div>
          {read && (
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
        {(!read || error) && (
          <form onSubmit={access} className="my-5">
            <label htmlFor="token" className="block font-semibold">
              Workbench read token
            </label>
            <div className="mt-1.5 flex flex-wrap gap-2.5">
              <input
                id="token"
                type="password"
                autoComplete="off"
                value={input}
                onChange={(e) => {
                  setInput(e.target.value);
                }}
                required
              />
              <button type="submit">Open Journal</button>
            </div>
          </form>
        )}
        {error && (
          <p className="text-[#953e27]" role="alert">
            {error}
          </p>
        )}
        {read && !data && !error && (
          <p role="status">Loading recorded evidence…</p>
        )}
        <div className="mt-5 grid gap-4">
          {read && data?.kind === "run" && (
            <RunInspector run={data.run} read={read} />
          )}
          {read && data?.kind === "version" && (
            <Fragment key={data.version.version_id}>
              <ObservedHead version={data.version.version_id} read={read} />
              <MemoryCard item={data.version} detail />
              {data.version.previous_version_id && (
                <PreviousVersionDiff
                  before={data.version.previous_version_id}
                  after={data.version.version_id}
                  read={read}
                />
              )}
              <VersionUses id={data.version.version_id} read={read} />
            </Fragment>
          )}
          {read && data?.kind === "versions" && (
            <MemoryCollection
              key={revision}
              initial={data.values}
              read={read}
            />
          )}
          {read && data?.kind === "event" && (
            <EventCard item={data.event} detail read={read} />
          )}
          {read && data?.kind === "timeline" && (
            <TimelineFeed initial={data.page} read={read} />
          )}
        </div>
      </main>
    </div>
  );
}
