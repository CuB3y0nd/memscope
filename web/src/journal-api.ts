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
  if (response.status === 401) throw new Error("This read token was rejected.");
  if (response.status === 404)
    throw new Error("The requested record was not found.");
  if (!response.ok) throw new Error("The Journal could not load this view.");
  return response.json();
}
