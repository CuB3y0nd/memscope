import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { JournalError, readJournal } from "../../journal/client";
import { reviewDetail, type ReviewDetail } from "../../journal/evidence/review";
import { Loading, ReadError } from "../../ui/status";
import { ComparisonView } from "./comparison";
import { repairLabel, sourceLabel } from "./conclusions";

/** Replace the last successful query value when its release is withdrawn. */
async function readPublication(id: string, signal: AbortSignal) {
  try {
    return await readJournal(`memory-reviews/${id}`, reviewDetail, signal);
  } catch (error) {
    if (error instanceof JournalError && error.status === 404) return null;
    throw error;
  }
}

/** Fetch only the current publication. A failed refresh must hide the old copy. */
export default function MemoryReview({ id }: { id: string }) {
  const review = useQuery({
    queryKey: ["memory-reviews", id],
    queryFn: ({ signal }) => readPublication(id, signal),
    meta: { revocable: true },
  });
  return (
    <main className="workbench">
      <div className="workbench-content">
        <Link
          className="inline-flex w-fit items-center gap-1 text-accent hover:underline"
          to="/workbench"
          search={{}}
          activeOptions={{ exact: true }}
        >
          <ArrowLeft size={16} aria-hidden="true" /> All memory reviews
        </Link>
        {review.isPending && <Loading>Opening memory review…</Loading>}
        {review.isError && <ReadError error={review.error} />}
        {review.isSuccess &&
          (review.data ? (
            <Review {...review.data} />
          ) : (
            <ReadError error={new JournalError(404)} />
          ))}
      </div>
    </main>
  );
}

function Review({ evidence, behavior }: ReviewDetail) {
  const { passages, stored, title, verdict, basis, comparison } = evidence;
  return (
    <>
      <h1 className="wrap-anywhere">{title}</h1>
      <section aria-labelledby="source-heading" className="surface">
        <div className="grid grid-cols-1 gap-3 p-5 lg:grid-cols-[1fr_auto_1fr] lg:gap-6">
          <div className="min-w-0 space-y-3">
            <h2 id="source-heading">What was said</h2>
            {passages.map(({ role, text }, index) => (
              <blockquote
                key={index}
                className="leading-relaxed whitespace-pre-wrap wrap-anywhere"
              >
                <span className="mr-2 text-sm font-medium text-muted">
                  {role === "user" ? "User" : "Assistant"}
                </span>{" "}
                {text}
              </blockquote>
            ))}
          </div>
          <ArrowRight
            size={18}
            className="self-center text-muted max-lg:rotate-90"
            aria-hidden="true"
          />
          <div className="min-w-0 space-y-3">
            <h2>What was stored</h2>
            <blockquote className="leading-relaxed whitespace-pre-wrap wrap-anywhere">
              {stored}
            </blockquote>
          </div>
        </div>
        <div className="flex flex-wrap gap-x-4 gap-y-1 border-t border-rule bg-canvas/50 px-5 py-3">
          <h3
            className={`text-[1rem] ${verdict === "distorted" ? "text-warn" : "text-ink"}`}
          >
            {sourceLabel[verdict]}
          </h3>
          <p className="min-w-0 flex-[1_1_28rem] leading-relaxed wrap-anywhere">
            {basis}
          </p>
        </div>
      </section>
      {comparison ? (
        <ComparisonView behavior={behavior} comparison={comparison} />
      ) : (
        <section className="space-y-1" aria-labelledby="impact-heading">
          <h2 id="impact-heading">{repairLabel.untested}</h2>
          <p className="text-muted">
            This review covers the original conversation and the saved memory. A
            comparison would show how the agent answered before and after a
            correction.
          </p>
        </section>
      )}
    </>
  );
}
