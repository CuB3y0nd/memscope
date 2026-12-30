import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { ArrowUpRight, CircleAlert, Clock3, ShieldCheck } from "lucide-react";
import { useId, useRef, useState } from "react";
import { useRecentTasks } from "../../evidence/activity/tasks";
import { FindingConcernTag } from "../../evidence/finding-concern-tag";
import { findingLabel } from "../../evidence/finding-title";
import { taskInputPreview } from "../../evidence/task-input";
import { readJournal } from "../../journal/client";
import { findingPath } from "../../journal/evidence/finding";
import { overview, type OverviewData } from "../../journal/overview";
import { SelectField } from "../../ui/select-field";
import { Loading, ReadError } from "../../ui/status";
import { comparisonWorkflow, findingWorkflow } from "../findings/status";
import { ChartLoading } from "./chart-loading";
import { CheckChart } from "./check-chart";
import { DayResults } from "./day-results";
import { count, duration } from "./format";
import { UseTiming } from "./use-timing";
import { UsageChart } from "./usage-chart";

const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

/** Put actionable work and recorded check activity on the Workbench landing page. */
export function Overview() {
  const [days, setDays] = useState("7");
  const [selected, setSelected] = useState<string>();
  const details = useId();
  const checkChart = useRef<HTMLElement>(null);
  const data = useQuery({
    queryKey: ["overview", zone, days],
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({ zone, days });
      return readJournal(`overview?${params.toString()}`, overview, signal);
    },
    placeholderData: keepPreviousData,
  });
  const activity = data.isSuccess ? data.data : undefined;

  return (
    <div className="dashboard">
      {data.isError && <ReadError error={data.error} />}
      {activity && <Metrics data={activity} />}
      {data.isPending && (
        <div className="dashboard-metrics" aria-hidden="true">
          {Array.from({ length: 3 }, (_, index) => (
            <div className="surface dashboard-metric-loading" key={index} />
          ))}
        </div>
      )}
      <section
        className="dashboard-analytics"
        aria-labelledby="recorded-activity"
      >
        <header className="analytics-head">
          <h2 id="recorded-activity">Recorded Activity</h2>
          <SelectField
            label="Activity date range"
            value={days}
            onValueChange={(value) => {
              setDays(value);
              setSelected(undefined);
            }}
            options={[
              { value: "7", label: "Last 7 days" },
              { value: "30", label: "Last 30 days" },
            ]}
          />
        </header>
        {data.isPending && <Loading>Reading recorded activity…</Loading>}
        {!data.isError && (
          <>
            <div className="analytics-charts">
              <section
                className="surface dashboard-chart check-chart"
                aria-labelledby="outcome-title"
                aria-busy={!activity}
                ref={checkChart}
              >
                <header className="section-head">
                  <h3 id="outcome-title">Outcome</h3>
                </header>
                {activity ? (
                  <CheckChart
                    key={activity.days.length}
                    days={activity.days}
                    selected={selected}
                    details={details}
                    select={(date) => {
                      setSelected(date === selected ? undefined : date);
                    }}
                  />
                ) : (
                  <ChartLoading kind="outcome" />
                )}
                {activity?.capture_gaps_reported && (
                  <footer className="dashboard-coverage">
                    <CircleAlert size={14} aria-hidden="true" />
                    <Link
                      to="/settings"
                      hash="sdk-connection"
                      className="overview-link"
                    >
                      Capture gaps reported
                    </Link>
                  </footer>
                )}
              </section>
              <div id={details} className="analytics-detail" hidden={!selected}>
                {selected && (
                  <DayResults
                    key={selected}
                    day={selected}
                    zone={zone}
                    close={() => {
                      checkChart.current
                        ?.querySelector<HTMLButtonElement>(
                          '[aria-expanded="true"]',
                        )
                        ?.focus();
                      setSelected(undefined);
                    }}
                  />
                )}
              </div>
              <UsageChart key={activity?.days.length} usage={activity?.usage} />
            </div>
            {activity && <UseTiming uses={activity.use_timing} />}
          </>
        )}
      </section>
      <div className="dashboard-work">
        <Priority data={activity} />
        <RecentTasks />
      </div>
    </div>
  );
}

function Metrics({ data }: { data: OverviewData }) {
  const repair = data.priority.find((item) => item.awaiting_approval);
  return (
    <section className="dashboard-metrics" aria-label="Current work">
      <Link
        to="/findings"
        search={{}}
        className="surface dashboard-metric"
        data-kind="open"
      >
        <CircleAlert aria-hidden="true" size={18} />
        <span>Open Findings</span>
        <ArrowUpRight
          className="metric-link-icon"
          size={15}
          aria-hidden="true"
        />
        <strong>{count(data.open_findings)}</strong>
        {data.used_findings !== "0" && (
          <small>{count(data.used_findings)} linked to model requests</small>
        )}
      </Link>
      {repair ? (
        <Link
          to="/findings"
          search={{ finding: findingPath(repair.entry) }}
          hash="repair-tests"
          className="surface dashboard-metric"
          data-kind="approval"
        >
          <ShieldCheck aria-hidden="true" size={18} />
          <span>Awaiting Approval</span>
          <ArrowUpRight
            className="metric-link-icon"
            size={15}
            aria-hidden="true"
          />
          <strong>{count(data.awaiting_approval)}</strong>
          <small>Review next repair</small>
        </Link>
      ) : (
        <div className="surface dashboard-metric" data-kind="approval">
          <ShieldCheck aria-hidden="true" size={18} />
          <span>Awaiting Approval</span>
          <strong>{count(data.awaiting_approval)}</strong>
        </div>
      )}
      <Link
        to="/checks"
        search={{ queue: true }}
        className="surface dashboard-metric"
        data-kind={data.pending_checks === "0" ? "quiet" : "waiting"}
      >
        <Clock3 aria-hidden="true" size={18} />
        <span>Checks Waiting</span>
        <ArrowUpRight
          className="metric-link-icon"
          size={15}
          aria-hidden="true"
        />
        <strong>{count(data.pending_checks)}</strong>
        {data.oldest_seconds !== null && (
          <small>
            Oldest {duration((BigInt(data.oldest_seconds) * 1000n).toString())}
          </small>
        )}
      </Link>
    </section>
  );
}

function Priority({ data }: { data: OverviewData | undefined }) {
  const prioritized = data?.priority ?? [];
  return (
    <section
      className="surface dashboard-panel dashboard-priority"
      aria-label="Findings"
    >
      <header className="section-head">
        <h2>Needs Attention</h2>
        <Link to="/findings" search={{}} className="overview-link">
          All findings
        </Link>
      </header>
      {data && !prioritized.length && (
        <p className="section-body text-muted">No open findings.</p>
      )}
      <ul className="dashboard-list priority-findings">
        {prioritized.map(
          ({ entry: item, comparison, awaiting_approval, verified_use }) => {
            const { title, concerns } = findingLabel(
              item.subject_kind,
              item.summary,
            );
            const stage = comparison
              ? comparisonWorkflow(
                  comparison.outcome,
                  comparison.repair,
                  comparison.declined
                    ? "declined"
                    : awaiting_approval
                      ? "ready"
                      : null,
                  comparison.related_only,
                )
              : findingWorkflow(item.investigation);
            return (
              <li key={findingPath(item)}>
                <Link to="/findings" search={{ finding: findingPath(item) }}>
                  <span className="finding-title-line">
                    <span className="priority-title">{title}</span>
                    <FindingConcernTag count={concerns} />
                  </span>
                  <span className="priority-meta">
                    <span className="finding-stage" data-stage={stage.group}>
                      {stage.label}
                    </span>
                    <time dateTime={item.checked_at}>
                      {new Date(item.checked_at).toLocaleDateString(undefined, {
                        month: "short",
                        day: "numeric",
                      })}
                    </time>
                  </span>
                  {verified_use && (
                    <span className="priority-use">Sent to a model</span>
                  )}
                </Link>
              </li>
            );
          },
        )}
      </ul>
    </section>
  );
}

function RecentTasks() {
  const tasks = useRecentTasks();
  return (
    <section
      className="surface dashboard-panel dashboard-recent"
      aria-label="Recent tasks"
    >
      <header className="section-head">
        <h2>Recent Tasks</h2>
        <div className="dashboard-links">
          <Link
            className="overview-link"
            to="/traces"
            search={{ trace: "memory" }}
          >
            Browse activity
          </Link>
          <Link
            className="overview-link"
            to="/traces"
            search={{ trace: "tasks" }}
          >
            All tasks
          </Link>
        </div>
      </header>
      {tasks.isError && <ReadError error={tasks.error} />}
      {tasks.isSuccess &&
        (tasks.data.tasks.length === 0 ? (
          <p className="section-body text-muted">No recorded tasks yet.</p>
        ) : (
          <ul className="dashboard-list dashboard-tasks">
            {tasks.data.tasks.slice(0, 3).map((task) => (
              <li key={`${task.source_id}/${task.run_id}`}>
                <Link
                  to="/traces"
                  search={{
                    trace: "tasks",
                    kind: "run",
                    id: task.run_id,
                    source: task.source_id,
                  }}
                >
                  <span className="truncate">
                    {taskInputPreview(task.input) ?? "Captured task"}
                  </span>
                  <span
                    className="finding-stage text-xs capitalize"
                    data-stage={
                      task.outcome === "completed"
                        ? "open"
                        : task.outcome === "failed"
                          ? "attention"
                          : undefined
                    }
                  >
                    {task.outcome ?? "No recorded result"}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        ))}
    </section>
  );
}
