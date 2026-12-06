import { useEffect, useState } from "react";
import { readJournal } from "./journal-api";

export type JournalPage<T> = { items: T[]; nextCursor: string | null };

type Request = { after: string | null };
type Load<T> = {
  request?: Request;
  items: T[];
  nextCursor?: string | null;
  error?: string;
};

/** Continue a Journal page without replacing records already shown. */
export function useJournalPages<T>({
  path,
  token,
  parse,
  initial,
}: {
  path: string;
  token: string;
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
    readJournal(url, token, controller.signal)
      .then(parse)
      .then((page) => {
        if (!controller.signal.aborted) {
          setLoad((current) => ({
            request,
            items: request.after
              ? [...current.items, ...page.items]
              : page.items,
            nextCursor: page.nextCursor,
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
                : "Could not read this Journal page.",
          }));
        }
      });
    return () => controller.abort();
  }, [path, token, parse, request]);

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
