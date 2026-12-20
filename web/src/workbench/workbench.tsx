import { skipToken, useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { Activity as ActivityIcon, Search } from "lucide-react";
import { lazy, Suspense, useRef, useState } from "react";
import { useReviewQueue } from "../checks/pending/queue";
import { ReviewLink } from "../checks/pending/link";
import { EvidenceLookup } from "../evidence/lookup";
import { findingHeadline } from "./findings/title";
import { useFindingEvidence } from "./findings/use-evidence";
import { readJournal } from "../journal/client";
import { findingDetail } from "../journal/evidence/finding";
import type { EvidenceReference } from "../journal/evidence/references";
import { useSettings } from "../journal/use-settings";
import { Loading, ReadError } from "../ui/status";

const FindingTabs = lazy(async () => ({
  default: (await import("./findings/tabs")).FindingTabs,
}));
const Inspector = lazy(() => import("../evidence/inspector"));
const Activity = lazy(async () => ({
  default: (await import("../evidence/activity/timeline")).Activity,
}));
const FindingList = lazy(async () => ({
  default: (await import("./findings/list")).FindingList,
}));

/** Browse findings and observations with one shared evidence Inspector. */
export function Workbench() {
  const {
    view,
    kind,
    id,
    source,
    through,
    finding,
    observation,
    observationSource,
  } = useSearch({
    from: "/workbench",
  });
  const navigate = useNavigate({ from: "/workbench" });
  const heading = useRef<HTMLHeadingElement>(null);
  const [searchOpen, setSearchOpen] = useState(false);
  const reference: EvidenceReference | undefined =
    kind === "check" && id
      ? { kind, id }
      : kind === "memory" && id
        ? { kind, id }
        : (kind === "run" || kind === "event") && id && source
          ? { kind, id, source, ...(through === undefined ? {} : { through }) }
          : undefined;
  const { capabilities, deployment } = useSettings();
  const checks = deployment?.checks === "available";
  const queue = useReviewQueue(checks);
  const work = checks && queue.isSuccess ? queue.data : undefined;
  const findings = deployment?.findings;
  const selected = findings === "available" ? finding : undefined;
  const detail = useQuery({
    queryKey: ["findings", selected],
    queryFn:
      selected === undefined
        ? skipToken
        : ({ signal }) =>
            readJournal(`findings/${selected}`, findingDetail, signal),
  });
  const savedFinding =
    detail.isSuccess &&
    reference?.kind === "event" &&
    through === detail.data.finding.through
      ? detail.data
      : undefined;
  const subject = savedFinding?.finding.subject;
  const checkedFinding =
    reference?.kind === "event" &&
    subject?.source_id === reference.source &&
    subject.event_id === reference.id
      ? savedFinding
      : undefined;
  const review = useFindingEvidence(
    savedFinding?.explanation && !checkedFinding ? selected : undefined,
  );
  const extraction = review.isSuccess ? review.data?.extraction : undefined;
  const conversation =
    reference?.kind === "event" &&
    extraction?.source_id === reference.source &&
    extraction.event_id === reference.id
      ? review.data?.conversation
      : undefined;
  const activity = view === "activity";
  const focus =
    observation && observationSource
      ? { id: observation, source: observationSource }
      : undefined;
  const home = !activity && !finding;
  let title = activity ? "Recorded activity" : "Overview";
  if (finding) {
    title = detail.isSuccess
      ? findingHeadline(
          detail.data.finding.subject_kind,
          detail.data.explanation?.reason ?? null,
        )
      : "Finding";
  }
  const section =
    view === "evidence" || view === "verification" ? view : "summary";

  return (
    <main
      className={reference ? "workbench with-inspector" : "workbench"}
      aria-labelledby="workbench-title"
    >
      <div className="workbench-content">
        <header className="workbench-header">
          <h1 id="workbench-title" ref={heading} tabIndex={-1}>
            {title}
          </h1>
          <div className="workbench-actions">
            {home && (
              <Link
                className="button quiet"
                to="/workbench"
                search={{ view: "activity" }}
              >
                <ActivityIcon size={16} aria-hidden="true" /> Browse activity
              </Link>
            )}
            <button
              type="button"
              className="button"
              aria-expanded={searchOpen}
              aria-controls="workbench-memory-search"
              onClick={() => {
                setSearchOpen(!searchOpen);
              }}
            >
              <Search size={16} aria-hidden="true" />{" "}
              {searchOpen ? "Close memory search" : "Search memory"}
            </button>
          </div>
        </header>
        <div id="workbench-memory-search" hidden={!searchOpen}>
          <EvidenceLookup />
        </div>
        {checks && queue.isError && (
          <p role="status" className="text-sm text-muted">
            Outstanding checks could not be read.
          </p>
        )}
        {home && (
          <Suspense fallback={<Loading>Loading findings…</Loading>}>
            <FindingList
              available={findings && findings === "available"}
              error={capabilities.error}
              queue={work}
            />
          </Suspense>
        )}
        {activity && (
          <Suspense fallback={<Loading>Loading recorded activity…</Loading>}>
            <Activity
              key={focus ? `${focus.source}/${focus.id}` : undefined}
              registration={deployment?.capture_sources}
              queue={work}
              focus={focus}
            />
          </Suspense>
        )}
        {finding && (
          <>
            {capabilities.isError && <ReadError error={capabilities.error} />}
            {(capabilities.isPending || (selected && detail.isPending)) && (
              <Loading>Reading the finding…</Loading>
            )}
            {findings === "unavailable" && (
              <p className="text-muted">
                Independent Findings are unavailable.
              </p>
            )}
            {detail.isError && <ReadError error={detail.error} />}
            {detail.isSuccess && (
              <ReviewLink page={work} subject={detail.data.finding.subject} />
            )}
            {detail.isSuccess && (
              <Suspense
                fallback={<Loading>Loading the investigation…</Loading>}
              >
                <FindingTabs detail={detail.data} section={section} />
              </Suspense>
            )}
          </>
        )}
      </div>
      {reference && (
        <Suspense
          fallback={
            <aside className="inspector" aria-label="Evidence Inspector">
              <div className="inspector-body">
                <Loading>Loading selected evidence…</Loading>
              </div>
            </aside>
          }
        >
          <Inspector
            reference={reference}
            conversation={conversation}
            checkedFinding={checkedFinding}
            registration={deployment?.capture_sources}
            close={() => {
              void navigate({
                search: { view, finding, observation, observationSource },
                replace: true,
              }).then(() => {
                heading.current?.focus();
              });
            }}
          />
        </Suspense>
      )}
    </main>
  );
}
