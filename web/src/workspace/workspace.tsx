import { useSettings } from "../journal/use-settings";
import * as Tabs from "@radix-ui/react-tabs";
import { skipToken, useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { ArrowRight, ScanSearch } from "lucide-react";
import { lazy, Suspense, useRef } from "react";
import { z } from "zod";
import { Activity } from "../evidence/activity";
import { EvidenceLookup } from "../evidence/lookup";
import type { EvidenceReference } from "../journal/evidence/references";
import { readJournal } from "../journal/client";
import { findingDetail } from "../journal/evidence/finding";

import { Loading, ReadError } from "../ui/status";
import { FindingEvidence } from "./findings/evidence";
import { FindingInbox } from "./findings/inbox";
import { FindingOverview } from "./findings/overview";
import { findingTitle } from "./findings/subject";
import { Verification } from "./verification/verification";

const viewNames = z.enum(["overview", "evidence", "verification"]);
const Inspector = lazy(() => import("../evidence/inspector"));

/** Finding-first Workbench with direct evidence lookup and one shared Inspector. */
export function Workspace() {
  const {
    view = "overview",
    kind,
    id,
    source,
    through,
    finding,
  } = useSearch({ from: "/workspace" });
  const navigate = useNavigate({ from: "/workspace" });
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

  return (
    <main className={`workspace${reference ? " with-inspector" : ""}`}>
      <aside
        className="workspace-sidebar"
        aria-label="Findings and evidence lookup"
      >
        {capabilities.isPending && <Loading>Checking availability…</Loading>}
        {capabilities.isError && <ReadError error={capabilities.error} />}
        <FindingInbox
          available={findings === "available"}
          selection={finding}
        />
        <EvidenceLookup />
      </aside>
      <section className="workspace-main" aria-labelledby="workspace-title">
        <header className="workspace-title">
          <h1 id="workspace-title" ref={heading} tabIndex={-1}>
            {detail.data
              ? findingTitle(detail.data.finding.subject_kind)
              : "Workspace"}
          </h1>
          <Link className="evidence-link" to="/setup" hash="rules">
            Manage rules
          </Link>
        </header>
        {selected && detail.isPending && (
          <Loading>Reading the finding…</Loading>
        )}
        {detail.isError && <ReadError error={detail.error} />}
        <Tabs.Root
          value={view}
          onValueChange={(value) => {
            void navigate({
              search: { view: viewNames.parse(value), finding },
            });
          }}
        >
          <Tabs.List className="tabs" aria-label="Investigation sections">
            <Tabs.Trigger value="overview">Overview</Tabs.Trigger>
            <Tabs.Trigger value="evidence">Evidence</Tabs.Trigger>
            <Tabs.Trigger value="verification">Verification</Tabs.Trigger>
          </Tabs.List>
          <Tabs.Content className="tab-panel" value="overview">
            {detail.data && <FindingOverview detail={detail.data} />}
            {!selected && (
              <section
                className="surface next-action"
                aria-label="Finding overview"
              >
                <span className="section-icon">
                  <ScanSearch aria-hidden="true" size={24} />
                </span>
                <h2>Investigate recorded memory</h2>
                {findings === "unavailable" && (
                  <p>
                    Independent Findings are unavailable. You can inspect
                    captured versions and the evidence recorded for a run.
                  </p>
                )}
                <Link
                  className="button primary"
                  to="/workspace"
                  search={{ view: "evidence" }}
                >
                  Browse recorded evidence{" "}
                  <ArrowRight aria-hidden="true" size={16} />
                </Link>
              </section>
            )}
          </Tabs.Content>
          <Tabs.Content className="tab-panel" value="evidence">
            {detail.data && <FindingEvidence detail={detail.data} />}
            {!selected && (
              <Activity registration={deployment?.capture_sources} />
            )}
          </Tabs.Content>
          <Tabs.Content className="tab-panel" value="verification">
            <Verification finding={selected} />
          </Tabs.Content>
        </Tabs.Root>
      </section>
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
