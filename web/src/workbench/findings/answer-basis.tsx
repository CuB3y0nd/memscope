import * as Collapsible from "@radix-ui/react-collapsible";
import * as Tabs from "@radix-ui/react-tabs";
import { ChevronDown } from "lucide-react";
import { EvidenceQuote } from "../../evidence/highlighted-text";
import type { AnswerTrace } from "../../journal/evidence/experiment";

type Copy = keyof AnswerTrace;
type Input = AnswerTrace[Copy];
type Memory = Input["submitted"][number];

const copies = { original: "Original Copy", corrected: "With the Edit" };
const issues = {
  unsupported_claim: "The reviewer found insufficient support for this claim.",
  contradiction: "The reviewer reported a conflict with the verified source.",
  missing_qualification: "The reviewer found a missing qualification.",
};

/** Pair the review annotation with the actual input to that same answer. */
export function AnswerBasis({
  trace,
  initialCopy,
}: {
  trace: AnswerTrace;
  initialCopy: Copy;
}) {
  return (
    <Tabs.Root defaultValue={initialCopy} className="answer-basis">
      <Tabs.List
        className="backtrace-runs answer-copies"
        aria-label="Answer evidence by copy"
      >
        <Tabs.Trigger value="original">{copies.original}</Tabs.Trigger>
        <Tabs.Trigger value="corrected">{copies.corrected}</Tabs.Trigger>
      </Tabs.List>
      {(["original", "corrected"] as const).map((copy) => (
        <Tabs.Content key={copy} value={copy}>
          <CopyEvidence input={trace[copy]} />
        </Tabs.Content>
      ))}
    </Tabs.Root>
  );
}

function CopyEvidence({ input }: { input: Input }) {
  const { review, submitted, retrieved } = input;
  const related = submitted.find(({ shared_excerpt }) => shared_excerpt);
  const targets = submitted.filter(
    (memory) => memory.edited && memory !== related,
  );
  const other = submitted.filter(
    (memory) => memory !== related && !memory.edited,
  );
  return (
    <div className="answer-basis-grid" data-reviewed={Boolean(review)}>
      {review && (
        <section
          aria-label="Independent answer annotation"
          className="answer-annotation"
        >
          <h5>Reviewer Annotation</h5>
          <blockquote>
            <mark>{review.excerpt}</mark>
          </blockquote>
          <p>{issues[review.kind]}</p>
        </section>
      )}
      <section
        className="answer-sources"
        aria-label="Memories sent to the model"
      >
        <div className="answer-sources-header">
          <h5>Memories Sent to the Model</h5>
          <span>
            {submitted.length} of {retrieved} recalled
          </span>
        </div>
        {related && <MemoryEvidence memory={related} />}
        {targets.map((memory) => (
          <MemoryEvidence key={memory.recall_position} memory={memory} />
        ))}
        {other.length > 0 && (
          <Collapsible.Root>
            <Collapsible.Trigger className="answer-other-sources">
              Other Submitted Memories ({other.length})
              <ChevronDown size={14} aria-hidden="true" />
            </Collapsible.Trigger>
            <Collapsible.Content>
              <MemoryList memories={other} />
            </Collapsible.Content>
          </Collapsible.Root>
        )}
      </section>
    </div>
  );
}

function MemoryList({ memories }: { memories: Memory[] }) {
  if (!memories.length) return null;
  return (
    <ul className="answer-source-list">
      {memories.map((memory) => (
        <li key={memory.recall_position}>
          <MemoryEvidence memory={memory} />
        </li>
      ))}
    </ul>
  );
}

function MemoryEvidence({ memory }: { memory: Memory }) {
  const excerpt = memory.shared_excerpt;
  const start = excerpt ? memory.text.indexOf(excerpt) : -1;
  return (
    <figure className="answer-source" data-related={Boolean(excerpt)}>
      <figcaption>
        <span>Recall {memory.recall_position + 1}</span>
        {memory.edited && <span>Patch Target</span>}
        {excerpt && <span>Shared Wording</span>}
      </figcaption>
      {excerpt && start >= 0 ? (
        <EvidenceQuote
          excerpt={{
            before: memory.text.slice(0, start),
            highlight: excerpt,
            after: memory.text.slice(start + excerpt.length),
            earlier: false,
            later: false,
          }}
        />
      ) : (
        <blockquote>{memory.text}</blockquote>
      )}
    </figure>
  );
}
