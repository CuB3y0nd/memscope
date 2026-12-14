import { useSettings } from "../journal/use-settings";
import * as Tabs from "@radix-ui/react-tabs";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { ArrowRight, ClipboardCheck, ScanSearch } from "lucide-react";
import { lazy, Suspense, useRef } from "react";
import { z } from "zod";
import { Activity } from "../evidence/activity";
import { EvidenceLookup } from "../evidence/lookup";
import type { EvidenceReference } from "../journal/evidence/references";

import { Loading, ReadError, Unknown } from "../ui/status";
import { FindingInbox } from "./findings/inbox";
import { FindingOverview } from "./findings/overview";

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
  const experiments = deployment?.experiments;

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
            Workspace
          </h1>
        </header>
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
            {finding && findings === "available" ? (
              <FindingOverview selection={finding} />
            ) : (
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
            <Activity registration={deployment?.capture_sources} />
          </Tabs.Content>
          <Tabs.Content className="tab-panel" value="verification">
            <section
              className="surface next-action"
              aria-label="Experiment verification"
            >
              <span className="section-icon">
                <ClipboardCheck aria-hidden="true" size={24} />
              </span>
              <h2>Repair verification</h2>
              {experiments === "unavailable" && (
                <Unknown>
                  Isolated experiments are unavailable in this deployment.
                </Unknown>
              )}
              {experiments === "available" && (
                <Unknown>
                  Choose a Finding with a verified native repair to review.
                </Unknown>
              )}
              <Link className="button" to="/setup">
                View runtime status
              </Link>
            </section>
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
