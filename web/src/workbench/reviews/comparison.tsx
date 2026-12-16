import * as Tabs from "@radix-ui/react-tabs";
import type {
  Behavior,
  Comparison,
  ReviewedAnswer,
} from "../../journal/evidence/review";
import { answerEffect, repairLabel } from "./conclusions";
import { Wording } from "./wording";

const verdictLabel = {
  distorted: "Repeated the error",
  supported: "Supported by the conversation",
  other_failure: "Missed the task",
  inconclusive: "Unclear",
} satisfies Record<ReviewedAnswer["verdict"], string>;

/** Keep the negative controls visible even when the target answer improves. */
export function ComparisonView({
  behavior,
  comparison,
}: {
  behavior: Behavior;
  comparison: Comparison;
}) {
  const { trials, replacement } = comparison;
  const normalBefore = trials.filter(
    ({ normal }) => normal.control.verdict === "supported",
  ).length;
  const normalAfter = trials.filter(
    ({ normal }) => normal.treatment.verdict === "supported",
  ).length;
  return (
    <section className="space-y-4" aria-labelledby="impact-heading">
      <div className="grid gap-4 lg:grid-cols-2 lg:gap-16">
        <div className="space-y-1">
          <p className="text-sm text-muted">Original answers</p>
          <h2
            id="impact-heading"
            className={behavior.repeated ? "text-danger" : ""}
          >
            {answerEffect(behavior)}
          </h2>
          <p>
            The model received the original memory in {behavior.exposed} of{" "}
            {behavior.tested} primary tests.
          </p>
        </div>
        <div className="space-y-1">
          <p className="text-sm text-muted">Correction test</p>
          <h2 className={behavior.repair === "recovered" ? "text-accent" : ""}>
            {repairLabel[behavior.repair]}
          </h2>
          <p>
            Normal task passed {normalBefore}/{trials.length} before and{" "}
            {normalAfter}/{trials.length} after.
          </p>
        </div>
      </div>
      <details className="text-muted">
        <summary className="w-fit cursor-pointer font-medium text-accent">
          Proposed correction · isolated copies only
        </summary>
        <p className="mt-2 max-w-prose whitespace-pre-wrap wrap-anywhere">
          {replacement}
        </p>
      </details>
      <Tabs.Root defaultValue="0">
        <Tabs.List className="tabs" aria-label="Test questions">
          {trials.map(({ primary }, index) => (
            <Tabs.Trigger key={primary.question} value={String(index)}>
              Question {index + 1}
            </Tabs.Trigger>
          ))}
          <Tabs.Trigger value="normal">Normal task</Tabs.Trigger>
        </Tabs.List>
        {trials.map(({ primary }, index) => (
          <Tabs.Content
            key={primary.question}
            value={String(index)}
            className="tab-panel"
          >
            <AnswerComparison pair={primary} />
          </Tabs.Content>
        ))}
        <Tabs.Content value="normal" className="tab-panel space-y-6">
          <p className="text-muted">
            The same separate question checked that the correction preserved
            useful information.
          </p>
          {trials.map(({ primary, normal }, index) => (
            <div key={primary.question}>
              <p className="mb-1 text-sm text-muted">
                Alongside question {index + 1}
              </p>
              <AnswerComparison pair={normal} />
            </div>
          ))}
        </Tabs.Content>
      </Tabs.Root>
    </section>
  );
}

function AnswerComparison({
  pair,
}: {
  pair: Comparison["trials"][number]["primary"];
}) {
  const sameRecord = [pair.control, pair.treatment].every(
    ({ submitted, returned_positions }) =>
      submitted.length === 1 &&
      submitted.some(({ position }) => returned_positions.includes(position)),
  );
  return (
    <section className="space-y-3">
      <h3 className="whitespace-pre-wrap wrap-anywhere">{pair.question}</h3>
      <div className="surface grid divide-y divide-rule lg:grid-cols-2 lg:divide-x lg:divide-y-0">
        <Answer
          title="Original copy"
          response={pair.control}
          other={sameRecord ? pair.treatment : undefined}
        />
        <Answer
          title="Corrected copy"
          response={pair.treatment}
          other={sameRecord ? pair.control : undefined}
        />
      </div>
    </section>
  );
}

/** Distinguish the selected record's retrieval rank from the actual inputs. */
function Answer({
  title,
  response,
  other,
}: {
  title: string;
  response: ReviewedAnswer;
  other: ReviewedAnswer | undefined;
}) {
  const {
    returned_positions: positions,
    submitted,
    answer,
    verdict,
    basis,
  } = response;
  const received = submitted.some(({ position }) =>
    positions.includes(position),
  );
  return (
    <article className="min-w-0 space-y-4 p-5">
      <h4 className="text-[1rem]">{title}</h4>
      <div className="space-y-1">
        <p className="text-sm font-medium text-muted">
          Memory sent to the model
          {submitted.length === 1 &&
            submitted[0] &&
            ` · Rank ${String(submitted[0].position + 1)}`}
        </p>
        {!received && (
          <p className="text-warn">
            {positions.length > 0
              ? `Selected memory returned at rank ${positions.map((rank) => rank + 1).join(", ")} but omitted from the request.`
              : "Selected memory was not retrieved."}
          </p>
        )}
        {submitted.map(({ text, position }, index) => (
          <blockquote
            key={index}
            className="border-s-2 border-rule ps-3 leading-relaxed whitespace-pre-wrap wrap-anywhere"
          >
            {submitted.length > 1 && (
              <span className="pr-2 text-muted">Rank {position + 1}</span>
            )}
            <Wording text={text} other={other?.submitted[0]?.text} />
          </blockquote>
        ))}
        {!submitted.length && <p>No memory was sent.</p>}
      </div>
      <div className="space-y-1">
        <p className="text-sm font-medium text-muted">Agent answer</p>
        <blockquote className="leading-relaxed whitespace-pre-wrap wrap-anywhere">
          <Wording text={answer} other={other?.answer} />
        </blockquote>
      </div>
      <div className="space-y-1 border-t border-rule pt-3">
        <p
          className={`font-medium ${verdict === "supported" ? "text-accent" : verdict === "distorted" ? "text-danger" : "text-warn"}`}
        >
          {verdictLabel[verdict]}
        </p>
        <p className="text-muted wrap-anywhere">{basis}</p>
      </div>
    </article>
  );
}
