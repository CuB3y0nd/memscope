import { useEffect, useState } from "react";
import type { JournalReader } from "./client";

/**
 * A validated page of Journal evidence.
 *
 * `through` is the inclusive receipt position used for both the rows and their
 * evidence links. Keep it as a decimal string to preserve integer precision.
 * A null cursor means the query has reached its last page.
 */
export type JournalPage<T> = {
  items: T[];
  through: string;
  nextCursor: string | null;
};

type Request = { after: string | null };
type Load<T> = {
  request?: Request;
  items: T[];
  through?: string;
  nextCursor?: string | null;
  error?: string;
};

/**
 * Load a page and append older records within the same Journal boundary.
 *
 * @param options The stable resource path, authorized reader, response parser,
 *   and optionally the initial page already loaded by the route.
 * @returns The loaded rows and status, plus actions to load older rows or
 *   restart from a fresh boundary.
 *
 * Key the calling view by resource and access scope. The hook aborts replaced
 * requests. If a continuation reports a changed boundary, it preserves the
 * existing rows and shows a restartable error.
 */
export function useJournalPages<T>({
  path,
  read,
  parse,
  initial,
}: {
  path: string;
  read: JournalReader;
  parse: (value: unknown) => JournalPage<T>;
  initial?: JournalPage<T>;
}) {
  const [request, setRequest] = useState<Request | undefined>(() =>
    initial ? undefined : { after: null },
  );
  const [load, setLoad] = useState<Load<T>>(() => initial ?? { items: [] });

  useEffect(() => {
    if (!request) return;
    const controller = new AbortController();
    const delimiter = path.includes("?") ? "&" : "?";
    const url = request.after
      ? `${path}${delimiter}after=${encodeURIComponent(request.after)}`
      : path;
    read(url, controller.signal)
      .then(parse)
      .then((page) => {
        if (!controller.signal.aborted) {
          setLoad((current) => {
            if (request.after !== null && page.through !== current.through) {
              return {
                ...current,
                request,
                error: "The history boundary changed. Restart this view.",
              };
            }
            return {
              ...page,
              request,
              items: request.after
                ? [...current.items, ...page.items]
                : page.items,
            };
          });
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
                : "Could not read this Journal page.",
          }));
        }
      });
    return () => {
      controller.abort();
    };
  }, [path, read, parse, request]);

  const pending = load.request !== request;

  function loadOlder() {
    const after = load.nextCursor;
    if (pending || !after) return;
    setRequest((current) => (current?.after === after ? current : { after }));
  }

  function restart() {
    setLoad({ items: [] });
    setRequest({ after: null });
  }

  return { ...load, pending, loadOlder, restart };
}
