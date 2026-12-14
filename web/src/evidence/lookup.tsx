import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useState, type SubmitEvent } from "react";
import { readJournal } from "../journal/client";
import { memorySearchResults } from "../journal/evidence/memory";
import { capturedMemory } from "../journal/evidence/references";
import { Loading, ReadError, Unknown } from "../ui/status";
import { EvidenceLink } from "./links";

/** Find recorded memory by its retained text and open an authorized version. */
export function EvidenceLookup({
  fallbackView,
}: {
  fallbackView?: "overview";
} = {}) {
  const [submitted, setSubmitted] = useState("");
  const [limit, setLimit] = useState(8);
  const matches = useQuery({
    queryKey: ["memory-search", submitted],
    queryFn: ({ signal }) =>
      readJournal("memories/search", memorySearchResults, signal, {
        query: submitted,
      }),
    enabled: submitted.length > 0,
  });

  function search(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const query = new FormData(event.currentTarget).get("query");
    if (
      typeof query !== "string" ||
      !query.trim() ||
      (query.match(/./gsu)?.length ?? 0) > 128
    )
      return;
    setLimit(8);
    if (query === submitted) void matches.refetch();
    else setSubmitted(query);
  }

  return (
    <section className="lookup" aria-label="Memory search">
      <h2>
        <Search aria-hidden="true" size={17} /> Memory search
      </h2>
      <form className="detail-stack" onSubmit={search}>
        <label className="field">
          <span className="sr-only">Search recorded memory</span>
          <input
            type="search"
            name="query"
            placeholder="Search memory text"
            maxLength={256}
            autoComplete="off"
            required
          />
        </label>
        <button className="button primary" type="submit">
          Search memory
        </button>
      </form>
      {submitted && matches.isPending && (
        <Loading>Searching recorded memory…</Loading>
      )}
      {matches.isError && <ReadError error={matches.error} />}
      {matches.isSuccess && (
        <>
          {matches.data.versions.length === 0 && (
            <Unknown>No retained versions match this text.</Unknown>
          )}
          <ul
            className="reference-list search-results"
            aria-label="Memory search results"
          >
            {matches.data.versions.slice(0, limit).map((match) => (
              <li key={match.version_id}>
                <Snippet text={match.text} query={submitted} />
                <EvidenceLink
                  reference={capturedMemory(match.version_id)}
                  fallbackView={fallbackView ?? "evidence"}
                >
                  Open observed version
                </EvidenceLink>
              </li>
            ))}
          </ul>
          {matches.data.versions.length > limit && (
            <button
              type="button"
              className="button"
              onClick={() => {
                setLimit(limit + 8);
              }}
            >
              Show more matches
            </button>
          )}
          {matches.data.truncated && (
            <Unknown>
              Only the 100 newest matching versions were returned.
            </Unknown>
          )}
        </>
      )}
    </section>
  );
}

function Snippet({ text, query }: { text: string; query: string }) {
  const literal = new RegExp(
    query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"),
    "iu",
  );
  const found = literal.exec(text);
  if (!found)
    return (
      <p className="wrap-anywhere">
        {text.slice(0, 160)}
        {text.length > 160 && "…"}
      </p>
    );
  const start = Math.max(0, found.index - 36);
  const after = found.index + found[0].length;
  const end = Math.min(text.length, after + 60);
  return (
    <p className="wrap-anywhere">
      {start > 0 && "…"}
      {text.slice(start, found.index)}
      <mark>{found[0]}</mark>
      {text.slice(after, end)}
      {end < text.length && "…"}
    </p>
  );
}
