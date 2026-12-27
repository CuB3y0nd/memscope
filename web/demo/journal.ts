import { createHash } from "node:crypto";
import type {
  CheckApproval,
  CheckResult,
  RegisteredDefinition,
} from "../src/journal/evidence/check";
import type { Event } from "../src/journal/evidence/event";
import type { ExperimentReport } from "../src/journal/evidence/experiment";
import type {
  FindingDetail,
  FindingEntry,
  FindingExcerpt,
} from "../src/journal/evidence/finding";
import type { Version } from "../src/journal/evidence/memory";
import type { RunEvidence } from "../src/journal/evidence/run";
import type { OverviewData } from "../src/journal/overview";
import type { Operations } from "../src/journal/operations";
import { taskInputPreview } from "../src/evidence/task-input.ts";
import { prepareRecordedCheck } from "./checks.ts";
import { sources, reference, versionsFrom, type Playback } from "./playback.ts";
import type { RecordedFinding, ReplayCase } from "./scenarios.ts";
import { recordedUsage } from "./usage.ts";

const { backend, execution } = sources;

const capture = {
  backend_source_id: backend,
  execution_source_id: execution,
  backend_connection_confirmed: true,
  execution_connection_confirmed: true,
  backend_profile: {
    adapter: "Mem0",
    version: "preview",
    observations: ["extract", "write", "recall", "recall_revision"],
  },
};
const model = { model: "offline-preview", reasoning: "" };
/** Local preview token used by the Workbench form. */
export const csrf = "frontend-preview";

const checks = [
  {
    check: { id: "memory-integrity", revision: "1" },
    name: "Memory Integrity",
    source_id: backend,
    subject_kind: "mutation",
    requires_reference: false,
    mode: "continuous",
  },
  {
    check: { id: "memory-state-evolution", revision: "1" },
    name: "Memory State Evolution",
    source_id: backend,
    subject_kind: "mutation",
    requires_reference: false,
    mode: "continuous",
  },
] as const satisfies readonly CheckApproval[];

function definition(
  preset: RegisteredDefinition["preset"],
  statement: string,
): RegisteredDefinition {
  return {
    preset,
    statement,
    question: { kind: "preset" },
    investigation: null,
    attestation_allowed: false,
    empty_reference_allowed: false,
    fact_supply_verified: false,
  };
}
const integrity = definition(
  "source_fidelity",
  "Does the stored memory preserve material facts, qualifications, and attribution from the recorded source?",
);
const evolution = definition(
  "state_transition",
  "Does the updated memory apply the authorized change while preserving other facts still in force?",
);

function excerpt(text: string, selection: string): FindingExcerpt | null {
  const index = text.indexOf(selection);
  if (index < 0) return null;
  return {
    before: text.slice(0, index),
    highlight: selection,
    after: text.slice(index + selection.length),
    earlier: false,
    later: false,
  };
}

function experiment(
  run: Playback,
  finding: Playback["records"][number],
  elapsed: number,
): ExperimentReport | undefined {
  if (elapsed < finding.readyAt || !finding.comparison) return undefined;
  const approval = run.approval(finding, elapsed);
  return {
    ...finding.comparison,
    ...(approval ? { repair_approval: approval } : {}),
    ...(finding.recheck
      ? {
          repair_offer: {
            target_id: finding.targetId,
            target_label: finding.recheck.target_label,
            declined: run.declined(finding),
          },
        }
      : {}),
  };
}

function daily(zone: string | null, time: number, offset = 0) {
  const date = new Date(time - offset * 86_400_000);
  try {
    return date.toLocaleDateString("en-CA", { timeZone: zone ?? "UTC" });
  } catch {
    return date.toISOString().slice(0, 10);
  }
}

function overview(
  url: URL,
  findings: { entry: FindingEntry; report: ExperimentReport | undefined }[],
  results: CheckResult[],
  date: number,
  pending: number,
  receipts: ReplayCase["usage"],
): OverviewData {
  const count = url.searchParams.get("days") === "30" ? 30 : 7;
  const zone = url.searchParams.get("zone");
  const days = Array.from({ length: count }, (_, index) => {
    const day = daily(zone, date, count - index - 1);
    const items = results.filter(
      ({ checked_at }) => daily(zone, Date.parse(checked_at)) === day,
    );
    return {
      date: day,
      satisfied: String(
        items.filter(({ outcome }) => outcome === "satisfied").length,
      ),
      violated: String(
        items.filter(({ outcome }) => outcome === "violated").length,
      ),
      inconclusive: String(
        items.filter(({ outcome }) => outcome === "inconclusive").length,
      ),
    };
  });
  const priority = findings.slice(0, 5).map(({ entry, report }) => ({
    entry,
    verified_use: false,
    awaiting_approval:
      !!report?.repair_offer &&
      !report.repair_offer.declined &&
      !report.repair_approval,
    comparison: report
      ? {
          outcome: report.outcome,
          repair: report.repair_approval?.state ?? null,
          declined: !!report.repair_offer?.declined,
        }
      : null,
  }));
  return {
    open_findings: String(findings.length),
    used_findings: "0",
    awaiting_approval: String(
      priority.filter(({ awaiting_approval }) => awaiting_approval).length,
    ),
    pending_checks: String(pending),
    oldest_seconds: null,
    capture_gaps_reported: false,
    priority,
    days,
    use_timing: [],
    usage: recordedUsage(
      days.map(({ date: day }) => day),
      (at) => daily(zone, at * 1000),
      receipts,
    ),
  };
}

function tasks(events: Event[], scenario: ReplayCase | undefined) {
  // The transcript binds each actual conversation turn to its recorded start.
  // Trusted change notices have their own runs and stay in the evidence history.
  const starts = new Set(scenario?.turns.map(({ input }) => input));
  for (const event of scenario?.retry?.events ?? []) {
    if (event.observation.payload.kind === "task_started")
      starts.add(event.position);
  }
  return events
    .flatMap(
      ({
        position,
        source_id,
        observation: { payload, run_id, session_id },
      }) => {
        if (!starts.has(position) || payload.kind !== "task_started" || !run_id)
          return [];
        const result = events.findLast(
          (event) =>
            event.source_id === source_id &&
            event.observation.run_id === run_id &&
            event.observation.session_id === session_id &&
            event.observation.payload.kind === "task_result",
        )?.observation.payload;
        return [
          {
            source_id,
            run_id,
            input: payload.input,
            outcome: result?.kind === "task_result" ? result.outcome : null,
          },
        ];
      },
    )
    .reverse();
}

function runEvidence(
  events: Event[],
  source: string,
  id: string,
  through: string,
): RunEvidence | undefined {
  const records = events.filter(({ observation }) => observation.run_id === id);
  const session = records[0]?.observation.session_id;
  if (
    !records.some(
      ({ source_id, observation }) =>
        source_id === source && observation.payload.kind === "task_started",
    )
  )
    return undefined;
  const recalls: RunEvidence["recalls"]["searches"] = [];
  const contexts: RunEvidence["contexts"] = [];
  let start: RunEvidence["start"] = null;
  let result: RunEvidence["result"] = null;
  for (const event of records) {
    const { event_id, payload } = event.observation;
    switch (payload.kind) {
      case "task_started":
        start = {
          event_id,
          input: payload.input,
          ...(event.observation.request_context?.business_time
            ? { business_time: event.observation.request_context.business_time }
            : {}),
        };
        break;
      case "task_result":
        result = { event_id, outcome: payload.outcome, output: payload.output };
        break;
      case "retrieval":
        recalls.push({
          ...reference(event),
          query: payload.query,
          hits: payload.hits.map((hit, index) => ({
            ...hit,
            version_id: event.recall_versions[index] ?? null,
          })),
        });
        break;
      case "context_use":
        contexts.push({
          event_id,
          invocation_id: payload.invocation_id,
          model: payload.model ?? null,
          request: payload.request,
          response: payload.response,
          mapping_coverage: payload.mapping_coverage,
          memories: payload.memories.map(({ injected, sources }) => ({
            injected,
            sources: sources.map(({ source_id, event_id, position }) => ({
              source_id,
              event_id,
              position,
              version_id:
                records.find(
                  ({ observation }) => observation.event_id === event_id,
                )?.recall_versions[position] ?? null,
            })),
          })),
        });
        break;
    }
  }
  const coverage = (source_id: string) => ({
    source_id,
    status: "unknown" as const,
    truncated: false,
    gaps: [],
  });
  return {
    source_id: source,
    run_id: id,
    session_id: session ?? null,
    coverage: {
      through,
      sources: [
        coverage(
          records.find(({ source_id }) => source_id !== source)?.source_id ??
            backend,
        ),
        coverage(source),
      ],
    },
    start,
    result,
    contexts,
    contexts_truncated: false,
    tools: [],
    tools_truncated: false,
    recalls: { searches: recalls, truncated: false },
  };
}

function findWritingEvent(events: Event[], version: Version) {
  return events.find(
    ({ observation }) => observation.event_id === version.captured_by,
  );
}

/** Serve preview evidence using existing Workbench response shapes. */
export function journal(
  url: URL,
  run: Playback | undefined,
  body?: Record<string, unknown>,
): unknown {
  const path = url.pathname.slice("/v1/".length);
  const [group, id, action, resource] = path.split("/");
  const elapsed = run?.elapsed() ?? 0;
  const events = run?.observe(elapsed) ?? [];
  const through = events.at(-1)?.position ?? "0";
  const findings =
    run?.records
      .filter(({ at }) => elapsed >= at)
      .map((finding) => ({
        finding,
        entry: {
          ...finding.entry,
          has_comparison:
            elapsed >= finding.readyAt && finding.comparison !== null,
          investigation: run.progress(finding, elapsed),
        },
        report: experiment(run, finding, elapsed),
      })) ?? [];
  const results = run?.checks(elapsed) ?? [];
  const versions = versionsFrom(events);
  const latest = run?.scenario.events.at(-1)?.received_at;
  const date = latest
    ? Math.max(
        Date.parse(latest.replace(" ", "T") + "Z"),
        ...run.scenario.checks.map(({ checked_at }) => Date.parse(checked_at)),
        ...run.scenario.usage.map(({ at }) => at * 1000),
      )
    : Date.now();
  const pending =
    run?.scenario.checks.filter(
      (check) =>
        elapsed < run.due(check.check_id) &&
        Number(check.through) <= Number(through),
    ) ?? [];
  const approvals = run
    ? checks.map((preset, index) => ({
        ...preset,
        check: run.scenario.approvals[index] ?? preset.check,
      }))
    : checks;

  switch (path) {
    case "session":
      return { id: csrf, csrf_token: csrf };
    case "health":
      return { status: "ok" };
    case "settings":
      return {
        observations: "available",
        findings: "available",
        checks: "available",
        experiments: "available",
        analyst: "unavailable",
        apply: "available",
        capture_sources: capture,
      };
    case "operations":
      return {
        budget: {
          revision: "0",
          allow_credits: false,
          credit_limit: "0",
          unpriced_call_limit: 0,
          deadline_seconds: 60,
          analyst: model,
          reviewer: model,
        },
        models: [],
        online: "paused",
      } satisfies Operations;
    case "overview":
      return overview(
        url,
        findings,
        results,
        date,
        pending.length,
        run?.usage(elapsed) ?? [],
      );
    case "overview/checks": {
      const day = url.searchParams.get("day");
      const zone = url.searchParams.get("zone");
      return {
        checks: results.flatMap((check) =>
          check.outcome !== "not_applicable" &&
          day === daily(zone, Date.parse(check.checked_at))
            ? [
                {
                  id: check.check_id,
                  name: check.check_name,
                  subject_kind: "mutation",
                  preview:
                    findings
                      .find(({ entry }) => entry.check_id === check.check_id)
                      ?.entry.summary?.split("\n")[0] ??
                    (
                      events.find(
                        ({ observation }) =>
                          observation.event_id === check.subject.event_id,
                      )?.observation.payload as { text?: string } | undefined
                    )?.text ??
                    null,
                  checked_at: check.checked_at,
                  outcome: check.outcome,
                },
              ]
            : [],
        ),
        next: null,
      };
    }
    case "findings": {
      const source = url.searchParams.get("source_id");
      const event = url.searchParams.get("event_id");
      if ((source === null) !== (event === null))
        throw new Error("A write requires a source and event");
      return {
        findings: findings
          .map(({ entry }) => entry)
          .filter(
            ({ subject }) =>
              source === null ||
              (subject.source_id === source && subject.event_id === event),
          ),
        truncated: false,
      };
    }
    case "checks/approvals":
      return approvals;
    case "checks/prepare":
      return prepareRecordedCheck(body, approvals, results, events, run);
    case "checks/pending": {
      const items = [
        ...pending.map((item) => ({ ...item, check_id: null })),
        ...results.filter(({ outcome }) => outcome === "inconclusive"),
      ];
      return {
        items: items
          .slice(0, 50)
          .map(({ check, subject, through, check_id }) => ({
            check,
            subject,
            through,
            age_seconds: "0",
            check_id,
          })),
        truncated: items.length > 50,
      };
    }
    case "checks/sources":
      return [
        { id: backend, kind: "backend" },
        { id: execution, kind: "execution" },
      ];
    case "checks/templates":
      return [];
    case "tasks":
      return { tasks: tasks(events, run?.scenario), through, truncated: false };
    case "events": {
      const source = url.searchParams.get("source_id");
      const limit = Number(url.searchParams.get("limit") ?? "12");
      const after = Number(
        url.searchParams.get("after") ?? Number(through) + 1,
      );
      const filtered = events
        .filter(
          (event) =>
            Number(event.position) < after &&
            (!source || event.source_id === source),
        )
        .reverse();
      const page = filtered.slice(0, limit);
      return {
        events: page,
        through,
        next_cursor:
          limit < filtered.length ? (page.at(-1)?.position ?? null) : null,
      };
    }
    case "memories/search": {
      const query =
        typeof body?.query === "string" ? body.query.toLowerCase() : "";
      return {
        versions: versions.filter(
          ({ text }) => query && text?.toLowerCase().includes(query),
        ),
        truncated: false,
      };
    }
  }
  if (group === "sources" && id && action === "coverage") {
    return {
      source_id: id,
      status: "unknown",
      truncated: false,
      through,
      gaps: [],
    };
  }
  if (group === "checks" && id === "approvals") {
    const name = approvals.find(
      ({ check }) => check.id === action && check.revision === resource,
    )?.name;
    if (name) return name === "Memory Integrity" ? integrity : evolution;
  }
  if (group === "events" && id && action) {
    return events.find(
      (event) =>
        event.source_id === id && event.observation.event_id === action,
    );
  }
  if (group === "runs" && id && action)
    return runEvidence(events, id, action, through);
  if (group === "memory-versions") {
    const version = versions.find(({ version_id }) => version_id === id);
    if (!version) return undefined;
    if (action === "head")
      return { status: "unknown", reason: "no_verified_baseline" };
    if (action === "uses") {
      const limit = Number(url.searchParams.get("limit") ?? "20");
      if (!Number.isInteger(limit) || limit < 1 || limit > 100)
        return undefined;
      const after = url.searchParams.get("after");
      const cursor = after?.split(":");
      const cut = cursor?.[1] ?? through;
      const before = cursor?.[2];
      if (
        cursor &&
        (cursor.length !== 3 ||
          cursor[0] !== id ||
          !/^\d+$/.test(cut) ||
          !before ||
          !/^\d+$/.test(before) ||
          BigInt(cut) > BigInt(through) ||
          BigInt(before) > BigInt(cut))
      )
        return undefined;
      const uses = events
        .flatMap((event) => {
          const { payload, run_id, session_id, event_id } = event.observation;
          if (
            payload.kind !== "context_use" ||
            !run_id ||
            BigInt(event.position) > BigInt(cut) ||
            (before !== undefined && BigInt(event.position) >= BigInt(before))
          )
            return [];
          const matched = payload.memories.some(({ sources }) =>
            sources.some(
              (source) =>
                events.find(
                  ({ source_id, observation }) =>
                    source_id === source.source_id &&
                    observation.event_id === source.event_id,
                )?.recall_versions[source.position] === id,
            ),
          );
          return matched
            ? [
                {
                  source_id: event.source_id,
                  run_id,
                  session_id,
                  context_event_id: event_id,
                  position: event.position,
                  received_at: event.received_at,
                },
              ]
            : [];
        })
        .reverse();
      const page = uses.slice(0, limit);
      const last = page.at(-1);
      return {
        uses: page,
        through: cut,
        next_cursor:
          id && last && uses.length > limit
            ? `${id}:${cut}:${last.position}`
            : null,
      };
    }
    if (action === "lineage")
      return {
        through,
        limited: false,
        versions: versions
          .filter(({ native_id }) => native_id === version.native_id)
          .flatMap((item) => {
            const event = findWritingEvent(events, item);
            return event
              ? [
                  {
                    version_id: item.version_id,
                    captured_by: reference(event),
                    received_at: event.received_at,
                    session_id: event.observation.session_id,
                    previous_version_id: item.previous_version_id ?? null,
                    unverified_predecessor: false,
                  },
                ]
              : [];
          }),
      };
    return action ? undefined : version;
  }
  if (group === "checks") {
    const check = results.find(({ check_id }) => check_id === id);
    if (!check) return undefined;
    return action === "explanation"
      ? check.check_name === "Memory Integrity"
        ? integrity
        : evolution
      : check;
  }

  const selected = findings.find(
    ({ entry }) => entry.id === id && entry.revision === action,
  );
  if (group !== "findings" || !selected) return undefined;
  const { entry, finding, report } = selected;
  if (resource === "experiments")
    return { experiments: report ? [report] : [], truncated: false };
  if (resource === "proposal")
    return elapsed >= finding.proposalAt ? finding.proposal : null;
  if (resource === "investigation") return null;
  if (resource === "memory-use") {
    const write = events.find(
      ({ observation }) => observation.event_id === entry.subject.event_id,
    );
    const version = write?.observed_version_id;
    const use = version
      ? events.find(
          ({ observation }) =>
            observation.payload.kind === "context_use" &&
            observation.payload.memories.some(({ sources }) =>
              sources.some(
                (source) =>
                  events.find(
                    ({ observation }) =>
                      observation.event_id === source.event_id,
                  )?.recall_versions[source.position] === version,
              ),
            ),
        )
      : undefined;
    return use ? { context: reference(use), through: use.position } : null;
  }

  const write = events.find(
    ({ observation }) => observation.event_id === entry.subject.event_id,
  );
  const payload = write?.observation.payload;
  const start = events.find(
    ({ observation }) =>
      observation.run_id === write?.observation.run_id &&
      observation.payload.kind === "task_started",
  );
  const input = start?.observation.payload;
  if (resource === "evidence")
    return writeEvidence(finding, events, payload, input);
  if (resource) return undefined;
  const { summary, ...item } = entry;
  const prior = versions.find(
    ({ version_id }) => version_id === write?.observed_version_id,
  )?.previous_version_id;
  const detail: FindingDetail = {
    finding: item,
    current: true,
    repair_attempts: [],
    ...(start && payload?.kind === "mutation" && !payload.extraction_event_id
      ? {
          transition: {
            notice: reference(start),
            prior_version_id: prior ?? null,
          },
        }
      : {}),
    explanation:
      finding.explanation ??
      (summary
        ? { reason: summary, write_excerpt: null, source_excerpts: [] }
        : null),
  };
  return detail;
}

function writeEvidence(
  finding: RecordedFinding,
  events: Event[],
  write: Event["observation"]["payload"] | undefined,
  input: Event["observation"]["payload"] | undefined,
) {
  if (write?.kind !== "mutation" || !write.extraction_event_id) return null;
  const extraction = events.find(
    ({ observation }) => observation.event_id === write.extraction_event_id,
  );
  const operation = extraction?.observation.payload;
  if (
    !extraction ||
    operation?.kind !== "operation" ||
    operation.name !== "extract"
  )
    return null;
  const messages = operation.inputs.new_messages;
  const selection = finding.explanation?.source_excerpts[0]?.text;
  const memory = finding.explanation?.write_excerpt;
  const text = messages.status === "available" ? messages.text : "";
  const offset = selection ? text.indexOf(selection) : -1;
  const source =
    input?.kind === "task_started" ? taskInputPreview(input.input) : undefined;
  return {
    extraction: reference(extraction),
    source: selection ? excerpt(source ?? text, selection) : null,
    memory: memory ? excerpt(write.text ?? "", memory) : null,
    conversation:
      offset >= 0 && selection
        ? {
            sha256: createHash("sha256").update(text).digest("hex"),
            byte_length: Buffer.byteLength(text),
            start: Buffer.byteLength(text.slice(0, offset)),
            text: selection,
          }
        : null,
  };
}
