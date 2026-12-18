import { Link } from "@tanstack/react-router";
import { Clock3 } from "lucide-react";
import type { EventRef } from "../../journal/evidence/check";
import { checksFor, type ReviewPage } from "./queue";

/** Separate outstanding reviews from confirmed findings, even in an empty inbox. */
export function ReviewLink({
  page,
  subject,
}: {
  page: ReviewPage | undefined;
  subject?: EventRef;
}) {
  if (!page) return null;
  const items = subject ? checksFor(page.items, subject) : page.items;
  if (!items.length) return null;
  const waiting = items.filter((item) => item.check_id === null).length;
  const unresolved = items.length - waiting;
  const label = [
    waiting &&
      (page.truncated
        ? "Awaiting review"
        : `${String(waiting)} awaiting review`),
    unresolved &&
      (page.truncated ? "Inconclusive" : `${String(unresolved)} inconclusive`),
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <Link
      className="evidence-link text-sm"
      to="/checks"
      search={{ queue: true, recording: subject }}
    >
      <Clock3 aria-hidden="true" size={14} />
      {subject ? label : `Checks · ${label}`}
    </Link>
  );
}
