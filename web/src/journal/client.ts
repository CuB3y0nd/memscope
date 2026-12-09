/**
 * Read a resource relative to the versioned Journal API.
 *
 * The caller controls cancellation and validates the response against the
 * schema for the selected resource.
 */
export type JournalReader = (
  path: string,
  signal: AbortSignal,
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
 * @returns Decoded JSON whose shape still needs validation.
 * @throws {JournalAccessError} The Journal rejected the credential.
 * @throws {Error} The resource is missing or the request could not complete.
 */
export async function readJournal(
  path: string,
  token: string,
  signal: AbortSignal,
): Promise<unknown> {
  const response = await fetch(`/v1/${path}`, {
    headers: { Authorization: `Bearer ${token}` },
    signal,
  });
  if (response.status === 401)
    throw new JournalAccessError("This read token was rejected.");
  if (response.status === 404)
    throw new JournalNotFoundError("The requested record was not found.");
  if (!response.ok) throw new Error("The Journal could not load this view.");
  const body: unknown = await response.json();
  return body;
}
