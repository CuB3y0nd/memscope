const roles = new Map([
  ["user", "User"],
  ["assistant", "Assistant"],
  ["system", "System"],
  ["developer", "Developer"],
  ["tool", "Tool"],
]);

/** A recorded message with its offset in the unmodified transcript. */
export type CapturedTurn = {
  start: number;
  role: string | undefined;
  text: string;
};

/** Read role prefixes while preserving multiline messages and their offsets. */
export function capturedTurns(text: string): CapturedTurn[] {
  const turns: CapturedTurn[] = [];
  let start = 0;
  let role: string | undefined;
  for (const match of text.matchAll(
    /^(user|assistant|system|developer|tool): /gm,
  )) {
    const end = match.index;
    if (end > start)
      turns.push({
        start,
        role,
        text: text.slice(start, end).replace(/[\r\n]+$/, ""),
      });
    role = roles.get(match[1] ?? "");
    start = end + match[0].length;
  }
  if (start < text.length)
    turns.push({
      start,
      role,
      text: text.slice(start).replace(/[\r\n]+$/, ""),
    });
  return turns;
}
