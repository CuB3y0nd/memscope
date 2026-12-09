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
  const [result, setResult] = useState<MemorySearchResults>();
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
    void search(input.trim());
  }

  async function search(query: string) {
    if (!query) {
      setError("Enter text to search recorded memories.");
      return;
    }
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    setPending(true);
    setError(undefined);
    try {
      const body = await read(
        `memories/search?query=${encodeURIComponent(query)}`,
        controller.signal,
      );
      if (active.current === controller)
        setResult(memorySearchResults.parse(body));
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
    setResult(undefined);
    setError(undefined);
    setPending(false);
  }

  const versions = result?.versions ?? initial;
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
              maxLength={128}
              value={input}
              onChange={(event) => {
                setInput(event.target.value);
              }}
              required
            />
            <button type="submit" disabled={pending}>
              Search
            </button>
            {result && (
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
            Showing the 100 most recent matches. Narrow the search to find older
            matching versions.
          </p>
        )}
      </section>
      {result?.versions.length === 0 && (
        <p role="status">No recorded memories match this search.</p>
      )}
      {!result && initial.length === 0 && (
        <p className="text-muted">
          No evidence recorded yet. Connect a Target to record evidence.
        </p>
      )}
      {versions.map((item) => (
        <MemoryCard key={item.version_id} item={item} detail={false} />
      ))}
    </Fragment>
  );
}
