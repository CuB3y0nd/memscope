import { useEffect, useState } from "react";
import { z } from "zod";
import { readJournal } from "./journal-api";
import { RunLink } from "./links";

const memoryUse = z.object({
  source_id: z.string(),
  run_id: z.string(),
  session_id: z.string(),
  context_event_id: z.string(),
  received_at: z.string(),
});

const usePage = z.object({
  uses: z.array(memoryUse),
  through: z.string().regex(/^(0|[1-9][0-9]*)$/),
  next_cursor: z.string().nullable(),
});

type Request = { after: string | null };
type Load = {
  request?: Request;
  uses: z.infer<typeof memoryUse>[];
  nextCursor?: string | null;
  error?: string;
};

/** Show model requests verified to use this exact historical version. */
export function VersionUses({ id, token }: { id: string; token: string }) {
  const [request, setRequest] = useState<Request>({ after: null });
  const [load, setLoad] = useState<Load>({ uses: [] });
  useEffect(() => {
    const controller = new AbortController();
    const route = `memory-versions/${encodeURIComponent(id)}/uses/page`;
    const url = request.after
      ? `${route}?after=${encodeURIComponent(request.after)}`
      : route;
    readJournal(url, token, controller.signal)
      .then((value) => usePage.parse(value))
      .then((page) => {
        if (!controller.signal.aborted) {
          setLoad((current) => ({
            request,
            uses: request.after ? [...current.uses, ...page.uses] : page.uses,
            nextCursor: page.next_cursor,
          }));
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setLoad((current) => ({
            ...current,
            request,
            error:
              error instanceof Error
                ? error.message
                : "Could not read recorded uses.",
          }));
        }
      });
    return () => controller.abort();
  }, [id, request, token]);

  const pending = load.request !== request;
  return (
    <section className="entry" aria-labelledby="recorded-uses">
      <h2 id="recorded-uses">Recorded uses</h2>
      {pending && <p role="status">Loading recorded uses…</p>}
      {load.error && (
        <>
          <p role="alert" className="error">
            {load.error}
          </p>
          <button
            onClick={() => {
              setLoad({ uses: [] });
              setRequest({ after: null });
            }}
          >
            Restart recorded uses
          </button>
        </>
      )}
      {!pending && !load.error && load.uses.length === 0 && (
        <p>No verified uses recorded for this version.</p>
      )}
      {load.uses.length > 0 && (
        <ul className="version-uses">
          {load.uses.map((use) => (
            <li key={use.context_event_id}>
              <div className="entry-heading">
                <RunLink source={use.source_id} id={use.run_id}>
                  Open Run Inspector <code>{use.run_id}</code>
                </RunLink>
                <time className="sequence">{use.received_at} UTC</time>
              </div>
              <span className="session">{use.session_id}</span>
            </li>
          ))}
        </ul>
      )}
      {!load.error && load.nextCursor && (
        <button
          className="uses-pagination"
          disabled={pending}
          onClick={() => setRequest({ after: load.nextCursor ?? null })}
        >
          Load older uses
        </button>
      )}
    </section>
  );
}
