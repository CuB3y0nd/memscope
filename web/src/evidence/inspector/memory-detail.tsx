import type { Version } from "../../journal/evidence/memory";
import { MemoryLineage } from "./memory-lineage";

/** Inspect one historical memory version and the evidence connected to it. */
export function MemoryDetail({ version }: { version: Version }) {
  return <MemoryLineage memory={version} />;
}
