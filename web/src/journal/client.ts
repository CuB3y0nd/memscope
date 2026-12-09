/**
 * Read a resource relative to the versioned Journal API.
 *
 * The caller controls cancellation and validates the response against the
 * schema for the selected resource.
 */
export type JournalReader = (
  path: string,
  signal: AbortSignal,
  body?: object,
) => Promise<unknown>;

/** The Journal rejected the read credential. */
export class JournalAccessError extends Error {}

/** The requested evidence or part is unavailable to this reader. */
export class JournalNotFoundError extends Error {}

/**
 * Fetch a resource below `/v1` using the current Journal read credential.
 *
 * @param path Journal resource path and any encoded query arguments.
 * @param token Read credential issued to this Workbench.
 * @param signal Cancels the HTTP request when the view is left.
 * @param body JSON body for a POST read. Omit for GET.
 * @returns Decoded JSON whose shape still needs validation.
 * @throws {JournalAccessError} The Journal rejected the credential.
 * @throws {Error} The resource is missing or the request could not complete.
 */
export async function readJournal(
  path: string,
  token: string,
  signal: AbortSignal,
  body?: object,
): Promise<unknown> {
  const headers = new Headers({ Authorization: `Bearer ${token}` });
  if (body !== undefined) headers.set("Content-Type", "application/json");
  const response = await fetch(`/v1/${path}`, {
    method: body === undefined ? "GET" : "POST",
    body: body === undefined ? null : JSON.stringify(body),
    headers,
    signal,
  });
  if (response.status === 401)
    throw new JournalAccessError("This read token was rejected.");
  if (response.status === 404)
    throw new JournalNotFoundError("The requested record was not found.");
  if (!response.ok) throw new Error("The Journal could not load this view.");
  const data: unknown = await response.json();
  return data;
}
