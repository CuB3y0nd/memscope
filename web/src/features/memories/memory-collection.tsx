import { Fragment, useEffect, useRef, useState, type SubmitEvent } from "react";
import type { JournalReader } from "../../journal/client";
import { MemoryCard } from "./memory-card";
import {
  memorySearchResults,
  type MemorySearchResults,
  type Version,
} from "./schema";

/** Search observed memory text and show exact versions already in the Journal. */
export function MemoryCollection({
  initial,
  read,
}: {
  initial: Version[];
  read: JournalReader;
}) {
  const [input, setInput] = useState("");
  const [completed, setCompleted] = useState<{
    query: string;
    similar: boolean;
    result: MemorySearchResults;
  }>();
  const [error, setError] = useState<string>();
  const [pending, setPending] = useState(false);
  const active = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      active.current?.abort();
    },
    [],
  );

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    void search(input);
  }

  async function search(query: string) {
    active.current?.abort();
    active.current = null;
    setCompleted(undefined);
    setPending(false);
    if (!query) {
      setError("Enter text to search recorded memories.");
      return;
    }
    if (Array.from(query).length > 128 || query.includes("\0")) {
      setError("Use up to 128 Unicode characters without a null character.");
      return;
    }
    const controller = new AbortController();
    active.current = controller;
    setPending(true);
    setError(undefined);
    try {
      const body = await read("memories/search", controller.signal, { query });
      if (active.current !== controller) return;
      const exact = memorySearchResults.parse(body);
      // Short, numeric-only, and punctuation-only terms remain literal.
      if (exact.versions.length || !/\p{L}{3}/u.test(query)) {
        setCompleted({ query, similar: false, result: exact });
        return;
      }
      const candidates = await read(
        "memories/search/similar",
        controller.signal,
        {
          query,
        },
      );
      if (active.current === controller)
        setCompleted({
          query,
          similar: true,
          result: memorySearchResults.parse(candidates),
        });
    } catch (cause: unknown) {
      if (active.current === controller)
        setError(
          cause instanceof Error
            ? cause.message
            : "The Journal could not search recorded memories.",
        );
    } finally {
      if (active.current === controller) {
        active.current = null;
        setPending(false);
      }
    }
  }

  function clear() {
    active.current?.abort();
    active.current = null;
    setInput("");
    setCompleted(undefined);
    setError(undefined);
    setPending(false);
  }

  const result = completed?.result;
  const similar = completed?.similar ?? false;
  const versions = result?.versions ?? (error || pending ? [] : initial);
  return (
    <Fragment>
      <section aria-label="Memory search" className="entry">
        <form onSubmit={submit}>
          <label htmlFor="memory-search" className="block font-semibold">
            Search recorded memory text
          </label>
          <div className="mt-1.5 flex flex-wrap gap-2.5">
            <input
              id="memory-search"
              type="search"
              autoComplete="off"
              value={input}
              onChange={(event) => {
                setInput(event.target.value);
              }}
              required
            />
            <button type="submit" disabled={pending}>
              Search
            </button>
            {input.length > 0 && (
              <button type="button" onClick={clear}>
                Clear search
              </button>
            )}
          </div>
        </form>
        {pending && <p role="status">Searching recorded memories…</p>}
        {error && (
          <p className="text-[#953e27]" role="alert">
            {error}
          </p>
        )}
        {result?.truncated && (
          <p role="status">
            {similar
              ? "Showing the 100 closest results."
              : "Showing the 100 most recent matches. Narrow the search to find older matching versions."}
          </p>
        )}
      </section>
      {result?.versions.length === 0 && (
        <p role="status">No recorded memories match this search.</p>
      )}
      {similar && versions.length > 0 && (
        <p role="status" className="font-semibold">
          No exact matches. Showing similar text.
        </p>
      )}
      {!result && !pending && !error && initial.length === 0 && (
        <p className="text-muted">
          No evidence recorded yet. Connect a Target to record evidence.
        </p>
      )}
      {versions.map((item) => (
        <MemoryCard
          key={item.version_id}
          item={item}
          detail={false}
          query={completed?.query}
          similar={similar}
        />
      ))}
    </Fragment>
  );
}
