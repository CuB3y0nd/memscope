import * as RadioGroup from "@radix-ui/react-radio-group";
import { Radio } from "../../ui/radio";
import { Checkbox } from "../../ui/checkbox";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCsrf } from "../../app/session-context";
import { JournalError, readJournal } from "../../journal/client";
import { checkResult, type CheckPreview } from "../../journal/evidence/check";
import { writeFields } from "../preview";
import { Passage } from "./excerpts";
import {
  reviewRequest,
  type Assessment,
  type Excerpt,
  type Offer,
} from "./review";

function reviewFailure(error: Error) {
  if (error instanceof JournalError) {
    if (error.status === 400)
      return "The excerpts or decision could not be verified against this recording.";
    if (error.status === 409)
      return "A decision already exists. Reopen the result.";
    if (error.status < 500) return error.message;
  }
  return "Receipt unavailable. Retry the same review to check its status.";
}

/** Let an explicitly authorized local reviewer judge this exact frozen write. */
export function WriteReview({
  offer,
  preview,
  job,
  onDirty,
}: {
  offer: Offer;
  preview: CheckPreview;
  job: string;
  onDirty: (dirty: boolean) => void;
}) {
  const csrf = useCsrf();
  const cache = useQueryClient();
  const [assessment, setAssessment] = useState<Assessment>();
  const [basis, setBasis] = useState("");
  const [source, setSource] = useState<Excerpt>();
  const [memory, setMemory] = useState<Excerpt>();
  const [witness, setWitness] = useState<number>();
  const [share, setShare] = useState(true);
  const submit = useMutation({
    mutationFn: (body: NonNullable<ReturnType<typeof reviewRequest>>) =>
      readJournal(
        `checks/reviews/${encodeURIComponent(job)}`,
        checkResult,
        new AbortController().signal,
        body,
        csrf,
      ),
    retry: false,
    onSuccess: async () => {
      onDirty(false);
      await cache.invalidateQueries({ queryKey: ["prepare-check"] });
    },
  });
  const fields = writeFields(preview.evidence);
  if (
    fields.some((field) => field.truncated || field.text === null) ||
    preview.gaps.length
  ) {
    return (
      <p role="alert">
        The full inputs are unavailable. No decision can be submitted.
      </p>
    );
  }
  const support = offer.support === "source";
  const sharing = assessment === "changed" && share;
  const citing = assessment === "preserved" && support;
  const proof = reviewRequest(offer, {
    assessment,
    basis,
    source,
    memory,
    witness,
    share,
  });
  const choices = [
    ["preserved", support ? "Meaning preserved" : "Meets the check"],
    ["changed", support ? "Meaning changed" : "Violates the check"],
    ["unknown", "Can't tell"],
  ] as const;
  return (
    <form
      className="detail-stack"
      onSubmit={(event) => {
        event.preventDefault();
        if (proof && !submit.isPending) submit.mutate(proof);
      }}
    >
      <fieldset
        className="detail-stack"
        disabled={submit.isPending}
        onChange={() => {
          onDirty(true);
        }}
      >
        <legend className="mb-2 text-sm font-semibold">Your assessment</legend>
        <RadioGroup.Root
          aria-label="Your assessment"
          className="flex flex-wrap gap-2"
          value={assessment ?? ""}
          disabled={submit.isPending}
          onValueChange={(next) => {
            const choice = choices.find(([value]) => value === next);
            if (choice) {
              setAssessment(choice[0]);
              onDirty(true);
            }
          }}
        >
          {choices.map(([value, label]) => (
            <label key={value} className="choice-row">
              <Radio value={value} />
              {label}
            </label>
          ))}
        </RadioGroup.Root>
        {assessment === "changed" && (
          <label className="flex items-center gap-2 text-sm">
            <Checkbox
              checked={share}
              onCheckedChange={(checked) => {
                setShare(checked);
                onDirty(true);
              }}
            />
            Include my reason and both excerpts in the public finding
          </label>
        )}
        {sharing && (
          <p className="text-sm">
            Select the conflicting words in the stored memory and a user
            message.
          </p>
        )}
        {citing && (
          <p className="text-sm">Select the input that supports this memory.</p>
        )}
        <RadioGroup.Root
          aria-label="Supporting input"
          className="divide-y divide-rule rounded-md border border-rule"
          value={witness === undefined ? "" : String(witness)}
          disabled={submit.isPending}
          onValueChange={(value) => {
            setWitness(Number(value));
            onDirty(true);
          }}
        >
          {fields.map((field) => {
            const stored = field.role === "Stored memory";
            const selected = stored ? memory : source;
            const quotable = stored || field.role === "New Messages";
            const chosen = selected?.slot === field.slot;
            return (
              <div key={`${field.role}-${String(field.slot)}`}>
                <Passage
                  field={field}
                  highlight={sharing && chosen ? selected.text : undefined}
                  {...(sharing && quotable
                    ? { choose: stored ? setMemory : setSource }
                    : {})}
                />
                {citing && !stored && (
                  <label className="mb-3 ml-3 flex items-center gap-2 text-sm">
                    <Radio value={String(field.slot)} />
                    Supported by this input
                  </label>
                )}
              </div>
            );
          })}
        </RadioGroup.Root>
        {assessment && (
          <label className="field">
            {sharing ? "Why was this flagged?" : "Review notes"}
            <textarea
              rows={3}
              value={basis}
              required
              onChange={(event) => {
                setBasis(event.currentTarget.value);
              }}
              placeholder={
                sharing
                  ? "Describe the difference and why it matters."
                  : "Explain how the evidence supports your decision."
              }
            />
            {new TextEncoder().encode(basis.trim()).length > 1024 && (
              <span className="text-danger">
                Shorten the explanation to 1,024 bytes.
              </span>
            )}
          </label>
        )}
        {submit.error && (
          <p role="alert" className="text-danger">
            {reviewFailure(submit.error)}
          </p>
        )}
        {assessment && (
          <button
            type="submit"
            className="button primary self-start"
            disabled={!proof || submit.isPending}
          >
            {assessment === "changed"
              ? "Publish finding"
              : assessment === "unknown"
                ? "Record as inconclusive"
                : "Confirm review"}
          </button>
        )}
      </fieldset>
    </form>
  );
}
