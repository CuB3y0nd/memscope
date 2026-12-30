import { skipToken, useQuery } from "@tanstack/react-query";
import {
  Link,
  useLocation,
  useNavigate,
  useSearch,
} from "@tanstack/react-router";
import { lazy, Suspense, useRef } from "react";
import { useReviewQueue } from "../checks/pending/queue";
import { ReviewLink } from "../checks/pending/link";
import { FindingConcernTag } from "../evidence/finding-concern-tag";
import { findingHeadline } from "../evidence/finding-title";
import { useFindingEvidence } from "./findings/use-evidence";
import { readJournal } from "../journal/client";
import { findingDetail } from "../journal/evidence/finding";
import type { EvidenceReference } from "../journal/evidence/references";
import { useSettings } from "../journal/use-settings";
import { Loading, ReadError } from "../ui/status";
import { readWorkbenchSearch, traceView } from "./location";

const Overview = lazy(async () => ({
  default: (await import("./overview")).Overview,
}));

const FindingCase = lazy(async () => ({
  default: (await import("./findings/detail")).FindingCase,
}));
const Inspector = lazy(() => import("../evidence/inspector"));
const Traces = lazy(async () => ({
  default: (await import("./traces")).Traces,
}));
const FindingList = lazy(async () => ({
  default: (await import("./findings/list")).FindingList,
}));

/** Browse findings and observations with one shared evidence Inspector. */
export function Workbench({
  destination = "overview",
}: {
  destination?: "overview" | "findings" | "traces";
}) {
  const {
    view,
    trace,
    kind,
    id,
    source,
    through,
    finding,
    observation,
    observationSource,
  } = useSearch({ strict: false, select: readWorkbenchSearch });
  const path = useLocation({ select: (location) => location.pathname });
  const to = path === "/findings" || path === "/traces" ? path : "/workbench";
  const navigate = useNavigate();
  const heading = useRef<HTMLHeadingElement>(null);
  const reference: EvidenceReference | undefined =
    kind === "check" && id
      ? { kind, id }
      : kind === "memory" && id
        ? { kind, id }
        : (kind === "run" || kind === "event") && id && source
          ? { kind, id, source, ...(through === undefined ? {} : { through }) }
          : undefined;
  const { capabilities, deployment } = useSettings();
  const traces = destination === "traces" || view === "activity";
  const tracePage = traceView({ trace, view, observation });
  const inbox = destination === "findings" && !finding;
  const focus =
    observation && observationSource
      ? { id: observation, source: observationSource }
      : undefined;
  const home = !traces && !inbox && !finding;
  const checks = !home && deployment?.checks === "available";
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
    detail.isSuccess &&
      detail.data.explanation &&
      reference?.kind === "event" &&
      typeof through === "string" &&
      BigInt(through) >= BigInt(detail.data.finding.through) &&
      !checkedFinding
      ? selected
      : undefined,
  );
  const extraction = review.isSuccess ? review.data?.extraction : undefined;
  const conversation =
    reference?.kind === "event" &&
    extraction?.source_id === reference.source &&
    extraction.event_id === reference.id
      ? review.data?.conversation
      : undefined;
  let title = traces ? "Traces" : inbox ? "Findings" : "Overview";
  let concernCount = 0;
  if (finding) {
    const publication = detail.data?.explanation;
    concernCount = (publication?.concerns?.length ?? 0) + 1;
    title = detail.isSuccess
      ? findingHeadline(
          detail.data.finding.subject_kind,
          publication?.reason ?? null,
        )
      : "Finding";
  }
  return (
    <main className="workbench-page" aria-labelledby="workbench-title">
      <header className="workbench-header">
        <div className="min-w-0">
          {finding && (
            <Link to="/findings" search={{}} className="finding-back">
              Back to findings
            </Link>
          )}
          <div className="finding-title-line flex-wrap gap-x-2.5">
            <h1 id="workbench-title" ref={heading} tabIndex={-1}>
              {title}
            </h1>
            <FindingConcernTag count={concernCount} />
          </div>
        </div>
        {traces && (
          <nav className="trace-destinations" aria-label="Trace views">
            <Link
              to="/traces"
              search={{ trace: "tasks" }}
              activeOptions={{ includeSearch: true }}
              aria-current={tracePage === "tasks" ? "page" : undefined}
            >
              Tasks
            </Link>
            <Link
              to="/traces"
              search={{ trace: "memory" }}
              activeOptions={{ includeSearch: true }}
              aria-current={tracePage === "memory" ? "page" : undefined}
            >
              Memory Activity
            </Link>
          </nav>
        )}
      </header>
      <div
        className="workbench-panes"
        data-inspecting={reference !== undefined}
      >
        <div className="workbench-body workbench-content">
          {checks && queue.isError && (
            <p role="status" className="text-sm text-muted">
              Outstanding checks could not be read.
            </p>
          )}
          {home && (
            <Suspense fallback={null}>
              <Overview />
            </Suspense>
          )}
          {inbox && (
            <Suspense fallback={null}>
              <FindingList
                available={findings && findings === "available"}
                error={capabilities.error}
                queue={work}
              />
            </Suspense>
          )}
          {traces && (
            <Suspense fallback={null}>
              <Traces
                view={tracePage}
                queue={work}
                focus={focus}
                findingsAvailable={findings === "available"}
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
                  <FindingCase detail={detail.data} />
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
                  to,
                  search: {
                    view,
                    trace,
                    finding,
                    observation,
                    observationSource,
                  },
                  replace: true,
                }).then(() => {
                  heading.current?.focus();
                });
              }}
            />
          </Suspense>
        )}
      </div>
    </main>
  );
}
