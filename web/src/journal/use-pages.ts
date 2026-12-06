import { useEffect, useState } from "react";
import type { JournalReader } from "./client";

/** One validated page at a fixed knowledge boundary. */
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

/** Continue a Journal page without replacing records already shown. */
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
