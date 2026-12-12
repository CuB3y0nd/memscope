import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { Search } from "lucide-react";
import { useState, type SubmitEvent } from "react";
import { z } from "zod";
import { readJournal } from "../journal/client";
import { memorySearchResults } from "../journal/evidence/memory";
import {
  capturedMemory,
  opaqueReference,
} from "../journal/evidence/references";
import { Loading, ReadError, Unknown } from "../ui/status";
import { EvidenceLink } from "./links";

const referenceKinds = z.enum(["memory", "event", "run", "check"]);

/** Search retained literal text or open a known opaque evidence reference. */
export function EvidenceLookup() {
  const navigate = useNavigate({ from: "/workspace" });
  const [submitted, setSubmitted] = useState("");
  const [limit, setLimit] = useState(8);
  const [kind, setKind] = useState<z.infer<typeof referenceKinds>>("memory");
  const [error, setError] = useState<string>();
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

  function open(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const id = opaqueReference.safeParse(fields.get("reference"));
    const source = opaqueReference.safeParse(fields.get("source"));
    const needsSource = kind === "event" || kind === "run";
    if (!id.success || (needsSource && !source.success)) {
      setError(
        needsSource
          ? "Enter an exact reference and its registered source."
          : "Enter an exact reference.",
      );
      return;
    }
    setError(undefined);
    void navigate({
      to: "/workspace",
      search: {
        view: "evidence",
        kind,
        id: id.data,
        ...(needsSource && source.success ? { source: source.data } : {}),
      },
    });
  }

  return (
    <section className="lookup" aria-label="Evidence lookup">
      <h2>
        <Search aria-hidden="true" size={17} /> Evidence lookup
      </h2>
      <form className="detail-stack" onSubmit={search}>
        <label className="field">
          <span>Search recorded memory</span>
          <input
            type="search"
            name="query"
            placeholder="Search retained text"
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
                <EvidenceLink reference={capturedMemory(match.version_id)}>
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
      <details className="lookup-ref">
        <summary>Open known reference</summary>
        <form className="detail-stack" onSubmit={open}>
          <label className="field">
            <span>Reference type</span>
            <select
              value={kind}
              onChange={(event) => {
                const next = referenceKinds.parse(event.currentTarget.value);
                setKind(next);
              }}
            >
              <option value="memory">Memory version</option>
              <option value="event">Journal event</option>
              <option value="run">Recorded run</option>
              <option value="check">Check result</option>
            </select>
          </label>
          {(kind === "event" || kind === "run") && (
            <label className="field">
              <span>Source</span>
              <input
                name="source"
                required
                autoComplete="off"
                maxLength={128}
              />
            </label>
          )}
          <label className="field">
            <span>Reference ID</span>
            <input
              name="reference"
              required
              autoComplete="off"
              maxLength={128}
            />
          </label>
          {error && (
            <p role="alert" className="text-danger">
              {error}
            </p>
          )}
          <button type="submit" className="button">
            Open reference
          </button>
        </form>
      </details>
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
