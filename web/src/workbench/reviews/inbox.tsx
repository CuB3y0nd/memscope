import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { ChevronRight } from "lucide-react";
import { readJournal } from "../../journal/client";
import { reviewInbox } from "../../journal/evidence/review";
import { ReadError } from "../../ui/status";
import { answerEffect, repairLabel, sourceLabel } from "./conclusions";

/** Show the owner's published reviews separately from rule violations. */
export function ReviewInbox() {
  const inbox = useQuery({
    queryKey: ["memory-reviews"],
    queryFn: ({ signal }) => readJournal("memory-reviews", reviewInbox, signal),
    meta: { revocable: true },
  });
  if (inbox.isError) return <ReadError error={inbox.error} />;
  if (!inbox.data?.reviews.length) return null;
  return (
    <section className="findings" aria-labelledby="reviews-title">
      <h2 id="reviews-title">Memory reviews</h2>
      <div className="surface divide-y divide-rule">
        {inbox.data.reviews.map(({ id, title, verdict, behavior }) => (
          <Link
            key={id}
            to="/workbench"
            search={{ review: id }}
            className="group grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-5 gap-y-1 px-5 py-4 hover:bg-accent-bg/50 focus-visible:outline-offset-[-3px] lg:grid-cols-[minmax(0,1fr)_minmax(18rem,0.8fr)_auto]"
          >
            <div className="space-y-1">
              <p className="font-semibold wrap-anywhere group-hover:text-accent">
                {title}
              </p>
              <p
                className={
                  verdict === "distorted"
                    ? "text-sm text-warn"
                    : "text-sm text-muted"
                }
              >
                {sourceLabel[verdict]}
              </p>
            </div>
            <div className="col-start-1 space-y-1 text-sm lg:col-start-2">
              <p
                className={
                  behavior.repeated ? "font-medium text-danger" : "text-muted"
                }
              >
                {answerEffect(behavior)}
              </p>
              {behavior.tested > 0 && (
                <p
                  className={
                    behavior.repair === "recovered"
                      ? "text-accent"
                      : "text-muted"
                  }
                >
                  {repairLabel[behavior.repair]}
                </p>
              )}
            </div>
            <ChevronRight
              className="col-start-2 row-span-2 row-start-1 text-muted lg:col-start-3 lg:row-span-1"
              size={18}
              aria-hidden="true"
            />
          </Link>
        ))}
      </div>
      {inbox.data.truncated && (
        <p className="text-sm text-muted">
          Showing the latest {inbox.data.reviews.length} publications.
        </p>
      )}
    </section>
  );
}
