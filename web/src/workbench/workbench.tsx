import * as Tabs from "@radix-ui/react-tabs";
import { skipToken, useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { Activity as ActivityIcon, Search } from "lucide-react";
import { lazy, Suspense, useRef, useState } from "react";
import { EvidenceLookup } from "../evidence/lookup";
import { readJournal } from "../journal/client";
import { findingDetail } from "../journal/evidence/finding";
import type { EvidenceReference } from "../journal/evidence/references";
import { useSettings } from "../journal/use-settings";
import { Loading, ReadError } from "../ui/status";
import { FindingEvidence } from "./findings/evidence";
import { findingTitle } from "./findings/subject";
import { FindingSummary } from "./findings/summary";
import { findingSection } from "./location";
import { Verification } from "./verification/verification";

const Inspector = lazy(() => import("../evidence/inspector"));
const MemoryReview = lazy(() => import("./reviews/detail"));
const ReviewInbox = lazy(async () => ({
  default: (await import("./reviews/inbox")).ReviewInbox,
}));
const Activity = lazy(async () => ({
  default: (await import("../evidence/activity")).Activity,
}));
const FindingList = lazy(async () => ({
  default: (await import("./findings/list")).FindingList,
}));

/** Browse findings and observations with one shared evidence Inspector. */
export function Workbench() {
  const { view, kind, id, source, through, finding, review } = useSearch({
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
  const activity = view === "activity";
  const home = !activity && !finding;
  let title = activity ? "Recorded activity" : "Overview";
  if (finding) {
    title = detail.data
      ? findingTitle(detail.data.finding.subject_kind)
      : "Finding";
  }
  const section =
    view === "evidence" || view === "verification" ? view : "summary";

  if (review) {
    return (
      <Suspense fallback={<Loading>Opening memory review…</Loading>}>
        <MemoryReview key={review} id={review} />
      </Suspense>
    );
  }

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
        {home && (
          <Suspense fallback={<Loading>Checking for memory reviews…</Loading>}>
            <ReviewInbox />
          </Suspense>
        )}
        {home && (
          <Suspense fallback={<Loading>Loading findings…</Loading>}>
            <FindingList
              available={findings && findings === "available"}
              error={capabilities.error}
            />
          </Suspense>
        )}
        {activity && (
          <Suspense fallback={<Loading>Loading recorded activity…</Loading>}>
            <Activity registration={deployment?.capture_sources} />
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
            {detail.data && (
              <Tabs.Root
                value={section}
                onValueChange={(value) => {
                  void navigate({
                    search: { view: findingSection.parse(value), finding },
                  });
                }}
              >
                <Tabs.List className="tabs" aria-label="Investigation sections">
                  <Tabs.Trigger value="summary">Summary</Tabs.Trigger>
                  <Tabs.Trigger value="evidence">Evidence</Tabs.Trigger>
                  <Tabs.Trigger value="verification">Verification</Tabs.Trigger>
                </Tabs.List>
                <Tabs.Content className="tab-panel" value="summary">
                  <FindingSummary detail={detail.data} />
                </Tabs.Content>
                <Tabs.Content className="tab-panel" value="evidence">
                  <FindingEvidence detail={detail.data} />
                </Tabs.Content>
                <Tabs.Content className="tab-panel" value="verification">
                  <Verification finding={finding} />
                </Tabs.Content>
              </Tabs.Root>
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
            registration={deployment?.capture_sources}
            setRunPosition={(position) => {
              void navigate({
                search: (current) =>
                  current.kind === "run" &&
                  current.source === source &&
                  current.id === id
                    ? { ...current, through: position }
                    : current,
              });
            }}
            close={() => {
              void navigate({ search: { view, finding }, replace: true }).then(
                () => {
                  heading.current?.focus();
                },
              );
            }}
          />
        </Suspense>
      )}
    </main>
  );
}
