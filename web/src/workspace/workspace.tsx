import * as Tabs from "@radix-ui/react-tabs";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import {
  ArrowRight,
  ClipboardCheck,
  FileSearch,
  ScanSearch,
} from "lucide-react";
import { lazy, Suspense, useRef } from "react";
import { z } from "zod";
import { Activity } from "../evidence/activity";
import { EvidenceLookup } from "../evidence/lookup";
import { readJournal } from "../journal/client";
import type { EvidenceReference } from "../journal/evidence/references";
import { settings } from "../journal/settings";
import { Loading, ReadError, Unknown } from "../ui/status";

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
  } = useSearch({ from: "/workspace" });
  const navigate = useNavigate({ from: "/workspace" });
  const heading = useRef<HTMLHeadingElement>(null);
  const reference: EvidenceReference | undefined =
    kind === "memory" && id
      ? { kind, id }
      : kind === "run" && id && source
        ? { kind, id, source, ...(through === undefined ? {} : { through }) }
        : kind === "event" && id && source
          ? { kind, id, source }
          : undefined;
  const capabilities = useQuery({
    queryKey: ["settings"],
    queryFn: ({ signal }) => readJournal("settings", settings, signal),
  });
  const findings = capabilities.data?.findings;
  const experiments = capabilities.data?.experiments;

  return (
    <main className={`workspace${reference ? " with-inspector" : ""}`}>
      <aside
        className="workspace-sidebar"
        aria-label="Findings and evidence lookup"
      >
        <section className="finding-sidebar">
          <h2>
            <FileSearch aria-hidden="true" size={17} /> Findings
          </h2>
          {capabilities.isPending && <Loading>Checking availability…</Loading>}
          {capabilities.isError && <ReadError error={capabilities.error} />}
          {findings === "unavailable" && (
            <p className="text-muted">
              Independent Findings are unavailable in this deployment.
            </p>
          )}
          {findings === "available" && (
            <p className="text-muted">
              Open Setup to check registered rule coverage.
            </p>
          )}
        </section>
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
              search: (current) => ({
                ...current,
                view: viewNames.parse(value),
              }),
            });
          }}
        >
          <Tabs.List className="tabs" aria-label="Investigation sections">
            <Tabs.Trigger value="overview">Overview</Tabs.Trigger>
            <Tabs.Trigger value="evidence">Evidence</Tabs.Trigger>
            <Tabs.Trigger value="verification">Verification</Tabs.Trigger>
          </Tabs.List>
          <Tabs.Content className="tab-panel" value="overview">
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
                  Independent Findings are unavailable. You can inspect captured
                  versions and the evidence recorded for a run.
                </p>
              )}
              <Link
                className="button primary"
                to="/workspace"
                search={(current) => ({ ...current, view: "evidence" })}
              >
                Browse recorded evidence{" "}
                <ArrowRight aria-hidden="true" size={16} />
              </Link>
            </section>
          </Tabs.Content>
          <Tabs.Content className="tab-panel" value="evidence">
            <Activity registration={capabilities.data?.capture_sources} />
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
            registration={capabilities.data?.capture_sources}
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
              void navigate({ search: { view }, replace: true }).then(() => {
                heading.current?.focus();
              });
            }}
          />
        </Suspense>
      )}
    </main>
  );
}
