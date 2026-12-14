import type { SourceDiagnostic } from "../../journal/specifications";

/** Reject oversized input at the same UTF-8 byte boundary as the compiler. */
export const maxSourceBytes = 256 * 1024;

/** Fingerprint the submitted bytes so a diagnostic cannot decorate another buffer. */
export async function sourceDigest(source: string): Promise<string> {
  const bytes = new TextEncoder().encode(source);
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  return Array.from(digest, (byte) => byte.toString(16).padStart(2, "0")).join(
    "",
  );
}

/** Translate the original UTF-8 range to the normalized UTF-16 editor document. */
export function editorRange(
  source: string,
  diagnostic: SourceDiagnostic,
): { from: number; to: number } | undefined {
  const bytes = new TextEncoder().encode(source);
  if (diagnostic.start > diagnostic.end || diagnostic.end > bytes.length)
    return undefined;

  const decoder = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });
  const offset = (end: number) =>
    decoder.decode(bytes.subarray(0, end)).replace(/\r\n?/g, "\n").length;
  try {
    return { from: offset(diagnostic.start), to: offset(diagnostic.end) };
  } catch {
    return undefined;
  }
}
