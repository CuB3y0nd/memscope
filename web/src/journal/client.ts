import { z } from "zod";

/** Status from an authenticated Journal resource. */
export class JournalError extends Error {
  /** The server's HTTP status without exposing its response body. */
  readonly status: number;

  constructor(status: number) {
    super(
      status === 401
        ? "Your session has ended."
        : status === 403
          ? "This evidence is outside your access."
          : status === 404
            ? "The requested evidence is unavailable."
            : "The Journal could not complete this request.",
    );
    this.status = status;
  }
}

/** Request an authorized resource using the same-origin browser session. */
export async function readJournal<T>(
  path: string,
  schema: z.ZodType<T>,
  signal: AbortSignal,
  body?: object,
): Promise<T> {
  const response = await fetch(`/v1/${path}`, {
    credentials: "same-origin",
    cache: "no-store",
    signal,
    ...(body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }),
  });
  if (!response.ok) throw new JournalError(response.status);
  const data: unknown = await response.json();
  return schema.parse(data);
}

const session = z.object({
  id: z.string(),
  csrf_token: z.string(),
});

/** Session metadata kept only in memory. The actual cookie is HttpOnly. */
export type Session = z.infer<typeof session>;

/** Check whether the current browser has an authorized Journal session. */
export function checkSession(signal: AbortSignal): Promise<Session> {
  return readJournal("session", session, signal);
}

/** Exchange a read credential for a same-origin browser session. */
export function openSession(
  token: string,
  signal: AbortSignal,
): Promise<Session> {
  return readJournal("session", session, signal, { token });
}

/** End the server session using its in-memory CSRF token. */
export async function closeSession(csrf: string, signal: AbortSignal) {
  const response = await fetch("/v1/session", {
    method: "DELETE",
    credentials: "same-origin",
    cache: "no-store",
    headers: { "X-CSRF-Token": csrf },
    signal,
  });
  if (!response.ok && response.status !== 401)
    throw new JournalError(response.status);
}
