import { createHash } from "node:crypto";
import type { CheckResult } from "../src/journal/evidence/check";
import type { Event } from "../src/journal/evidence/event";
import type { ExperimentReport } from "../src/journal/evidence/experiment";
import type {
  FindingDetail,
  FindingEntry,
  FindingExcerpt,
  FindingListItem,
} from "../src/journal/evidence/finding";
import type {
  LineageChange,
  Version,
  VersionLineage,
} from "../src/journal/evidence/memory";
import type { RunEvidence } from "../src/journal/evidence/run";
import type { OverviewData } from "../src/journal/overview";
import type { Operations } from "../src/journal/operations";
import { capturedTurns } from "../src/evidence/captured-conversation.ts";
import { eventPreview } from "../src/evidence/activity/event-title.ts";
import {
  findingHeadline,
  groupedReview,
} from "../src/evidence/finding-title.ts";
import { prepareRecordedCheck } from "./checks.ts";
import { sources, reference, versionsFrom, type Playback } from "./playback.ts";
import { replayCases } from "./scenarios.ts";
import type {
  RecordedEvent,
  RecordedFinding,
  ReplayCase,
} from "./scenarios.ts";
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
          ...(report.recovery &&
          report.recovery.original_memory === report.recovery.replacement_memory
            ? { related_only: true as const }
            : {}),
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
  const retryStarts = new Set(
    scenario?.retries.flatMap(({ events }) =>
      events.flatMap(({ observation }) =>
        observation.payload.kind === "task_started"
          ? [observation.event_id]
          : [],
      ),
    ),
  );
  return events
    .flatMap(
      ({
        position,
        source_id,
        observation: { event_id, payload, run_id, session_id },
      }) => {
        if (
          (!starts.has(position) && !retryStarts.has(event_id)) ||
          payload.kind !== "task_started" ||
          !run_id
        )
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
  const tools: RunEvidence["tools"] = [];
  let start: RunEvidence["start"] = null;
  let result: RunEvidence["result"] = null;
  for (const event of records) {
    const { event_id, payload } = event.observation;
    switch (payload.kind) {
      case "task_started":
        start = {
          event_id,
          input: payload.input,
          ...(event.observation.authentication
            ? { authentication: event.observation.authentication }
            : {}),
          ...(event.observation.request_context?.business_time
            ? { business_time: event.observation.request_context.business_time }
            : {}),
        };
        break;
      case "task_result":
        result = {
          event_id,
          outcome: payload.outcome,
          output: payload.output,
          ...(event.contents ? { contents: event.contents } : {}),
        };
        break;
      case "operation":
        if (payload.name === "tool")
          tools.push({
            event_id,
            tool_name: payload.inputs.tool_name,
            arguments: payload.inputs.arguments,
            status: payload.status,
            output: payload.output,
            ...(event.contents ? { contents: event.contents } : {}),
          });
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
          ...(event.contents ? { contents: event.contents } : {}),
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
    tools,
    tools_truncated: false,
    recalls: { searches: recalls, truncated: false },
  };
}

function findCapture(events: RecordedEvent[], version: Version) {
  return events.find(
    ({ source_id, observation }) =>
      source_id === version.source_id &&
      observation.event_id === version.captured_by,
  );
}

function lineageCapture(item: Version, event: RecordedEvent) {
  return {
    version_id: item.version_id,
    captured_by: reference(event),
    received_at: event.received_at,
    session_id: event.observation.session_id,
  };
}

function recordedLineage(
  events: RecordedEvent[],
  versions: Version[],
  anchor: Version,
  through: string,
  findings: RecordedFinding[],
): VersionLineage {
  const chain = [anchor];
  const scoped = versions.filter(
    ({ source_id }) => source_id === anchor.source_id,
  );
  for (let before = chain[0]?.previous_version_id; before;) {
    const previous = scoped.find(({ version_id }) => version_id === before);
    if (!previous || chain.includes(previous)) break;
    chain.unshift(previous);
    before = previous.previous_version_id;
  }
  for (let after = anchor.version_id; ;) {
    const next = scoped.filter(
      ({ previous_version_id }) => previous_version_id === after,
    );
    if (next.length !== 1 || !next[0] || chain.includes(next[0])) break;
    chain.push(next[0]);
    after = next[0].version_id;
  }
  const maxChanges = 4;
  const pairs = new Map<string, { position: bigint; change: LineageChange }>();
  for (const { entry, transition } of findings) {
    if (
      !transition?.replacement_version_id ||
      entry.subject.source_id !== anchor.source_id ||
      BigInt(entry.through) > BigInt(through)
    )
      continue;
    const { notice, replacement_version_id: replacementId } = transition;
    if (
      entry.subject.event_id !== anchor.captured_by &&
      replacementId !== anchor.version_id
    )
      continue;
    const earlier = scoped.find(
      ({ captured_by }) => captured_by === entry.subject.event_id,
    );
    const replacement = scoped.find(
      ({ version_id }) => version_id === replacementId,
    );
    if (!earlier || !replacement || earlier.native_id === replacement.native_id)
      continue;
    const earlierEvent = findCapture(events, earlier);
    const replacementEvent = findCapture(events, replacement);
    const capturedNotice = events.some(
      ({ source_id, observation }) =>
        source_id === notice.source_id &&
        observation.event_id === notice.event_id,
    );
    if (!earlierEvent || !replacementEvent || !capturedNotice) continue;
    pairs.set(`${earlier.version_id}/${replacement.version_id}`, {
      position: BigInt(replacementEvent.position),
      change: {
        earlier: lineageCapture(earlier, earlierEvent),
        replacement: lineageCapture(replacement, replacementEvent),
        notice,
        finding: { id: entry.id, revision: entry.revision },
      },
    });
  }
  const changes = [...pairs.values()].sort((a, b) =>
    Number(b.position - a.position),
  );
  return {
    through,
    limited: changes.length > maxChanges,
    versions: chain.flatMap((item) => {
      const event = findCapture(events, item);
      if (!event) return [];
      return [
        {
          ...lineageCapture(item, event),
          previous_version_id: item.previous_version_id ?? null,
          unverified_predecessor: Boolean(
            event.unverifiedPredecessor ||
            (event.previousEventId && !item.previous_version_id),
          ),
        },
      ];
    }),
    changes: changes.slice(0, maxChanges).map(({ change }) => change),
  };
}

/** Serve preview evidence using existing Workbench response shapes. */
export function journal(
  url: URL,
  run: Playback | undefined,
  body?: Record<string, unknown>,
): unknown {
  const path = url.pathname.slice("/v1/".length);
  const [group, id, action, resource, field, part] = path.split("/");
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
          summary: finding.explanation
            ? groupedReview(
                finding.explanation.reason,
                finding.explanation.concerns?.length ?? 0,
              )
            : finding.entry.summary,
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
  const triggers = run?.scenario.triggers ?? replayCases.dispatch.triggers;
  const approved = run ? triggers.approvals : [];
  const approvals = approved.map(({ binding }) => binding);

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
        checks: results.flatMap((check) => {
          if (
            check.outcome === "not_applicable" ||
            day !== daily(zone, Date.parse(check.checked_at))
          )
            return [];
          const finding = findings.find(
            ({ entry }) => entry.check_id === check.check_id,
          )?.entry;
          const payload = events.find(
            ({ source_id, observation }) =>
              source_id === check.subject.source_id &&
              observation.event_id === check.subject.event_id,
          )?.observation.payload;
          return [
            {
              id: check.check_id,
              name: check.check_name,
              subject_kind: "mutation",
              preview: finding?.summary
                ? findingHeadline(finding.subject_kind, finding.summary)
                : payload?.kind === "mutation"
                  ? payload.text
                  : null,
              checked_at: check.checked_at,
              outcome: check.outcome,
            },
          ];
        }),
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
    case "findings/inbox": {
      const limit = 32;
      const ordered = [...results].sort(
        (a, b) =>
          Date.parse(b.checked_at) - Date.parse(a.checked_at) ||
          (b.check_id > a.check_id ? 1 : -1),
      );
      const after = url.searchParams.get("after");
      const offset = after
        ? ordered.findIndex((check) => check.check_id === after)
        : -1;
      const entries = new Map(
        findings.map(({ entry }) => [entry.check_id, entry]),
      );
      const seen = new Set<string>();
      const items: { id: string; row: FindingListItem }[] = [];
      for (const [index, check] of ordered.entries()) {
        const entry = entries.get(check.check_id);
        const namespace = JSON.stringify([check.check, check.subject]);
        // Give captured Findings priority over grouping check summaries by subject.
        if (!entry && seen.has(namespace)) continue;
        seen.add(namespace);
        if ((after && offset === -1) || index <= offset) continue;
        if (entry) {
          items.push({ id: check.check_id, row: { kind: "violation", entry } });
        } else if (check.outcome === "inconclusive") {
          const payload = events.find(
            ({ source_id, observation }) =>
              source_id === check.subject.source_id &&
              observation.event_id === check.subject.event_id,
          )?.observation.payload;
          const text = payload && eventPreview(payload);
          const preview = text ? Array.from(text).slice(0, 180).join("") : null;
          items.push({
            id: check.check_id,
            row: {
              kind: "inconclusive",
              check: { ...check, outcome: check.outcome },
              preview,
            },
          });
        }
        if (items.length > limit) break;
      }
      const page = items.slice(0, limit);
      return {
        items: page.map(({ row }) => row),
        next: items.length > limit ? (page.at(-1)?.id ?? null) : null,
      };
    }
    case "checks/approvals":
      return approvals;
    case "checks/prepare":
      return prepareRecordedCheck(body, approvals, results, events, run);
    case "checks/pending": {
      const items = [
        ...pending.map((item) => ({ item, pending: true })),
        ...results
          .filter(({ outcome }) => outcome === "inconclusive")
          .map((item) => ({ item, pending: false })),
      ];
      return {
        items: items
          .slice(0, 50)
          .map(({ item: { check, subject, through, check_id }, pending }) => ({
            check,
            subject,
            through,
            age_seconds: "0",
            check_id: pending ? null : check_id,
            job_id: run?.scenario.check_jobs?.[check_id] ?? null,
          })),
        truncated: items.length > 50,
      };
    }
    case "checks/sources":
      return triggers.sources;
    case "checks/templates":
      return triggers.templates;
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
    return approved.find(
      ({ binding: { check } }) =>
        check.id === action && check.revision === resource,
    )?.definition;
  }
  if (group === "events" && id && action) {
    const event = events.find(
      (event) =>
        event.source_id === id && event.observation.event_id === action,
    );
    if (!resource) return event;
    if (
      !event ||
      resource !== "content" ||
      !field ||
      part === undefined ||
      !/^\d+$/.test(part)
    )
      return undefined;
    const index = Number(part);
    if (
      !event.contents?.some(
        (summary) => summary.field === field && index < summary.chunks,
      )
    )
      return undefined;
    const attachment = run?.scenario.attachments.find(
      ({ source_id, event_id }) => source_id === id && event_id === action,
    );
    const text = attachment?.parts[field]?.[index];
    return text === undefined ? undefined : { index, text };
  }
  if (group === "runs" && id && action)
    return runEvidence(events, id, action, through);
  if (group === "memory-versions") {
    const version = versions.find(({ version_id }) => version_id === id);
    if (!version) return undefined;
    if (action === "head") {
      const event = findCapture(events, version);
      const payload = event?.observation.payload;
      if (event && payload?.kind === "state_observed") {
        const snapshot = {
          event: reference(event),
          captured_at: payload.snapshot.captured_at,
        };
        const later = events.some(
          ({ source_id, position, observation: { payload } }) =>
            source_id === version.source_id &&
            BigInt(position) > BigInt(event.position) &&
            (payload.kind === "mutation" ||
              payload.kind === "state_observed") &&
            payload.native_id === version.native_id,
        );
        return later
          ? { status: "unknown", reason: "unverified_after_snapshot", snapshot }
          : { status: "known_at_snapshot", snapshot };
      }
      return { status: "unknown", reason: "no_verified_baseline" };
    }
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
    if (action === "lineage") {
      const cut = url.searchParams.get("through") ?? through;
      if (!/^\d+$/.test(cut) || BigInt(cut) > BigInt(through)) return undefined;
      const visibleEvents = events.filter(
        (event) => BigInt(event.position) <= BigInt(cut),
      );
      const visibleVersions = versionsFrom(visibleEvents);
      const anchor = visibleVersions.find(
        ({ version_id }) => version_id === id,
      );
      if (!anchor) return undefined;
      return recordedLineage(
        visibleEvents,
        visibleVersions,
        anchor,
        cut,
        findings.map(({ finding }) => finding),
      );
    }
    return action ? undefined : version;
  }
  if (group === "checks" && !action)
    return results.find(({ check_id }) => check_id === id);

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
  if (resource === "evidence") return writeEvidence(finding, events, payload);
  if (resource) return undefined;
  const { summary, ...item } = entry;
  const prior = versions.find(
    ({ version_id }) => version_id === write?.observed_version_id,
  )?.previous_version_id;
  const detail: FindingDetail = {
    finding: item,
    current: true,
    repair_attempts:
      item.investigation?.stage === "stopped" || item.has_comparison
        ? (finding.repair_attempts ?? [])
        : [],
    ...(finding.usage_repair ? { usage_repair: finding.usage_repair } : {}),
    ...(finding.transition
      ? { transition: finding.transition }
      : start && payload?.kind === "mutation" && !payload.extraction_event_id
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
  const cited = finding.explanation?.source_excerpts[0];
  const recent = cited?.slot === 1;
  const messages = recent
    ? operation.inputs.recent_messages
    : operation.inputs.new_messages;
  const selection = recent || cited?.slot === 4 ? cited.text : undefined;
  const memory = finding.explanation?.write_excerpt;
  const text = messages.status === "available" ? messages.text : "";
  const offset = selection ? text.indexOf(selection) : -1;
  const located =
    offset >= 0 && selection && offset === text.lastIndexOf(selection);
  const source = located
    ? capturedTurns(text).find(
        (turn) =>
          turn.role === "User" &&
          turn.start <= offset &&
          offset + selection.length <= turn.start + turn.text.length,
      )
    : undefined;
  return {
    extraction: reference(extraction),
    source: source && selection ? excerpt(source.text, selection) : null,
    memory: memory ? excerpt(write.text ?? "", memory) : null,
    conversation: located
      ? {
          field: recent
            ? "extraction_recent_messages"
            : "extraction_new_messages",
          sha256: createHash("sha256").update(text).digest("hex"),
          byte_length: Buffer.byteLength(text),
          start: offset,
          text: selection,
        }
      : null,
  };
}
