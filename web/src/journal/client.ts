/** Read a Journal resource through the active workbench session. */
export type JournalReader = (
  path: string,
  signal: AbortSignal,
) => Promise<unknown>;

/** The Journal rejected the read credential. */
export class JournalAccessError extends Error {}

/** Read one authorized Journal resource using the workbench token. */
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
    throw new Error("The requested record was not found.");
  if (!response.ok) throw new Error("The Journal could not load this view.");
  const body: unknown = await response.json();
  return body;
}
