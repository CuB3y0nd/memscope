import { EventLink } from "../../ui/evidence-links";
import type { RunEvidence } from "./schema";

type EventAction = { source: string; id: string; label: string };
type Note = { text: string; event?: EventAction };

function evidenceNote(run: RunEvidence): Note | undefined {
  const { start, context, recalls, result, source_id: source } = run;
  if (start === null) {
    return { text: "The task entry is missing from the recorded evidence." };
  }
  if (start.input.status !== "available") {
    return {
      text: "The recorded task input is incomplete or unavailable.",
      event: { source, id: start.event_id, label: "Inspect task entry" },
    };
  }

  const [mostRecentSearch] = recalls.searches;
  if (!mostRecentSearch) {
    return { text: "Search evidence is missing for this task." };
  }
  if (recalls.searches.every((search) => search.hits.length === 0)) {
    return {
      text: "The searches shown returned zero memories.",
      event: {
        source: mostRecentSearch.source_id,
        id: mostRecentSearch.event_id,
        label: "Inspect search evidence",
      },
    };
  }
  if (context === null) {
    return { text: "The model request is missing from the recorded evidence." };
  }

  const contextPart = context.contents?.find(
    ({ field }) => field === "model_context",
  );
  const contextEvent = {
    source,
    id: context.event_id,
    label: "Inspect model request",
  };
  if (
    contextPart?.status === "partial" ||
    (!contextPart && !context.fragment)
  ) {
    return {
      text: "The captured memory content in the model request is incomplete or unavailable.",
      event: contextEvent,
    };
  }
  if (context.retrieval === null) {
    return {
      text: "The model received a memory fragment with an unverified recall source.",
      event: contextEvent,
    };
  }
  if (context.retrieval.version_id === null) {
    return {
      text: "The fragment is linked to an exact recall slot. Its original write remains unverified.",
      event: {
        source: context.retrieval.source_id,
        id: context.retrieval.event_id,
        label: "Inspect the linked recall",
      },
    };
  }
  if (result === null) {
    return { text: "The task outcome is missing from the recorded evidence." };
  }
  if (result.contents?.some(({ status }) => status === "partial")) {
    return {
      text: "The recorded task output is incomplete.",
      event: { source, id: result.event_id, label: "Inspect task output" },
    };
  }
  return undefined;
}

/** Point to the first missing or unresolved evidence in the recorded task. */
export function RunEvidenceNote({ run }: { run: RunEvidence }) {
  const note = evidenceNote(run);
  if (!note) return null;
  return (
    <aside
      aria-label="What to inspect first"
      className="entry border-s-2 border-s-amber-500 text-sm"
    >
      <p className="mb-1 font-semibold">What to inspect first</p>
      <p>{note.text}</p>
      {note.event && (
        <EventLink source={note.event.source} id={note.event.id}>
          {note.event.label}
        </EventLink>
      )}
    </aside>
  );
}
