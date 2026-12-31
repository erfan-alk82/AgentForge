import { useState } from "react";
import { AlertTriangle, ArrowRight, Cpu, HardDrive, MemoryStick, Plus, ShieldAlert } from "lucide-react";
import { api } from "../api/client";
import { LoadError, LoadingState } from "../components/States";
import type { MonitoringSummary, Resources, Status } from "../api/types";
import { AuditPanel } from "../components/AuditPanel";
import { BudgetsPanel } from "../components/BudgetsPanel";
import { RoutingPanel } from "../components/RoutingPanel";
import { useResource } from "../hooks/useResource";
import { routeHref } from "../hooks/useHashRoute";
import { firstLine, formatBytes, formatDuration, formatTokens, modelLabel, relativeTime } from "../lib/format";

const SUMMARY_POLL_MS = 10_000;
const RESOURCE_POLL_MS = 3_000;
const WARN_PERCENT = 75;
const CRITICAL_PERCENT = 90;

export function MonitoringView() {
  const summary = useResource(api.monitoringSummary, SUMMARY_POLL_MS);
  const resources = useResource(api.resources, RESOURCE_POLL_MS);
  const budgets = useResource(api.providerBudgets, SUMMARY_POLL_MS);
  const status = useResource(api.status);
  const routing = useResource(api.routingReport, SUMMARY_POLL_MS);

  return (
    <div className="page page--wide">
      <header className="page__header">
        <div>
          <h1 className="page__title">Monitoring</h1>
          <p className="page__lede">All tasks and sessions, token use, and this machine's resources.</p>
        </div>
        <a className="btn btn--primary" href={routeHref.newTask}>
          <Plus size={16} aria-hidden /> New task
        </a>
      </header>
      <div className="dash">
      <div className="dash__main">
      {summary.error && !summary.data && (
        <LoadError message={summary.error} onRetry={summary.reload} />
      )}
      {summary.loading && !summary.data && <LoadingState label="Loading activity…" />}
      {summary.data && summary.data.pending_approvals > 0 && (
        <a className="attention" href={routeHref.approvals}>
          <ShieldAlert size={18} aria-hidden />
          <span dir="auto" className="attention__text">
            {summary.data.pending_approvals === 1
              ? "1 action is waiting for your approval"
              : `${summary.data.pending_approvals} actions are waiting for your approval`}
          </span>
          <span className="attention__action">
            Review <ArrowRight size={16} aria-hidden />
          </span>
        </a>
      )}
      {summary.data?.total_runs === 0 && (
        <div className="empty">
          <h2 className="empty__title">No tasks yet</h2>
          <p>Token use, activity per day and failures show up here after your first task.</p>
          <a className="btn" href={routeHref.newTask}>
            Start a task
          </a>
        </div>
      )}
      {summary.data && summary.data.total_runs > 0 && <SummaryPanel data={summary.data} />}
      {summary.data && summary.data.total_runs > 0 && (
        <>
          {routing.data && <RoutingPanel data={routing.data} />}
          {routing.error && !routing.data && <LoadError message={routing.error} onRetry={routing.reload} />}
        </>
      )}
      <AuditPanel />
      </div>
      <aside className="dash__aside" aria-label="This machine and budgets">
      {budgets.data && <BudgetsPanel data={budgets.data} />}
      <h2 className="section-title">Resources</h2>
      {resources.data ? (
        <ResourcePanel data={resources.data} status={status.data} />
      ) : resources.error ? (
        <LoadError message={resources.error} onRetry={resources.reload} />
      ) : (
        <LoadingState label="Measuring…" />
      )}
      </aside>
      </div>
    </div>
  );
}

function SummaryPanel({ data }: { data: MonitoringSummary }) {
  const failed = data.runs_by_status.failed ?? 0;
  const tiles = [
    { label: "Tasks", value: String(data.total_runs), note: `${data.runs_by_mode.team ?? 0} team` },
    { label: "Running now", value: String(data.active_runs), note: `${data.pending_approvals} awaiting approval` },
    { label: "Failed", value: String(failed), note: data.total_runs ? `${Math.round((failed / data.total_runs) * 100)}% of tasks` : "—" },
    { label: "Tokens", value: formatTokens(data.tokens.input + data.tokens.output), note: `${formatTokens(data.tokens.input)} in · ${formatTokens(data.tokens.output)} out` },
    { label: "Avg duration", value: data.avg_duration_s === null ? "—" : formatDuration(data.avg_duration_s), note: "completed tasks" },
  ];
  return (
    <>
      <ul className="tiles" aria-label="Totals">
        {tiles.map((tile) => (
          <li key={tile.label} className="tile">
            <span dir="auto" className="tile__label">{tile.label}</span>
            <span className="tile__value">{tile.value}</span>
            <span dir="auto" className="tile__note">{tile.note}</span>
          </li>
        ))}
      </ul>
      <div className="monitor-grid">
        <ActivityChart activity={data.activity} />
        <section className="panel" aria-labelledby="by-model">
          <h2 className="panel__title" id="by-model">
            Usage by task model
          </h2>
          {data.by_provider.length === 0 ? (
            <p className="field__hint">No tasks yet.</p>
          ) : (
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Model</th>
                  <th scope="col">Tasks</th>
                  <th scope="col">Tokens in</th>
                  <th scope="col">Tokens out</th>
                </tr>
              </thead>
              <tbody>
                {data.by_provider.map((row) => (
                  <tr key={row.provider_id ?? row.name}>
                    <th dir="auto" scope="row">
                      {modelLabel(row.name, row.model)}
                    </th>
                    <td>{row.runs}</td>
                    <td>{formatTokens(row.input_tokens)}</td>
                    <td>{formatTokens(row.output_tokens)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>
      {data.recent_failures.length > 0 && (
        <section aria-labelledby="failures">
          <h2 className="section-title" id="failures">
            Recent failures
          </h2>
          <ul className="provider-list">
            {data.recent_failures.map((f) => (
              <li key={f.id} className="provider-row">
                <a className="failure" href={routeHref.run(f.id)}>
                  <AlertTriangle size={14} aria-hidden />
                  <span dir="auto" className="failure__task">{firstLine(f.task)}</span>
                  <span className="field__hint">{f.error ?? "Unknown error"} · {relativeTime(f.at)}</span>
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

/** Tasks per day: one series, so one hue and no legend; hover and table give exact values. */
function ActivityChart({ activity }: { activity: MonitoringSummary["activity"] }) {
  const [active, setActive] = useState<number | null>(null);
  const max = Math.max(1, ...activity.map((d) => d.runs));
  const shown = active === null ? null : activity[active];
  return (
    <section className="panel" aria-labelledby="activity">
      <h2 className="panel__title" id="activity">
        Tasks per day <span className="field__hint">· last 14 days</span>
      </h2>
      <div className="chart" role="group" aria-label={`Tasks per day, maximum ${max}`}>
        <span className="chart__max">{max}</span>
        <div className="chart__bars" onMouseLeave={() => setActive(null)}>
          {activity.map((day, index) => (
            <button
              key={day.day}
              type="button"
              className="chart__slot"
              onMouseEnter={() => setActive(index)}
              onFocus={() => setActive(index)}
              onBlur={() => setActive(null)}
              aria-label={`${day.day}: ${day.runs} tasks, ${day.failed} failed`}
            >
              <span className="chart__bar" style={{ height: `${(day.runs / max) * 100}%` }} />
            </button>
          ))}
        </div>
        <div className="chart__axis" aria-hidden>
          <span>{activity[0]?.day.slice(5)}</span>
          <span>{activity.at(-1)?.day.slice(5)}</span>
        </div>
      </div>
      <p dir="auto" className="chart__readout" aria-live="polite">
        {shown
          ? `${shown.day}: ${shown.runs} tasks · ${shown.failed} failed · ${formatTokens(shown.tokens)} tokens`
          : "Hover or focus a day for details."}
      </p>
      <details className="output">
        <summary>Show as table</summary>
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Day</th>
              <th scope="col">Tasks</th>
              <th scope="col">Failed</th>
              <th scope="col">Tokens</th>
            </tr>
          </thead>
          <tbody>
            {activity.map((d) => (
              <tr key={d.day}>
                <th scope="row">{d.day}</th>
                <td>{d.runs}</td>
                <td>{d.failed}</td>
                <td>{formatTokens(d.tokens)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </section>
  );
}

function level(percent: number): "ok" | "warn" | "critical" {
  if (percent >= CRITICAL_PERCENT) return "critical";
  return percent >= WARN_PERCENT ? "warn" : "ok";
}

const LEVEL_LABEL = { ok: "Normal", warn: "High", critical: "Critical" };

function Meter({ label, icon, percent, detail }: { label: string; icon: React.ReactNode; percent: number; detail: string }) {
  const state = level(percent);
  return (
    <div className="meter" data-level={state}>
      <div className="meter__head">
        <span className="meter__label">
          {icon} {label}
        </span>
        <span className="meter__value">
          {percent.toFixed(0)}% <span dir="auto" className="meter__state">{LEVEL_LABEL[state]}</span>
        </span>
      </div>
      <div className="meter__track" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(percent)} aria-label={label}>
        <span className="meter__fill" style={{ width: `${Math.min(100, percent)}%` }} />
      </div>
      <span dir="auto" className="tile__note">{detail}</span>
    </div>
  );
}

function ResourcePanel({ data, status }: { data: Resources; status?: Status }) {
  return (
    <div className="panel stack">
      <Meter label="CPU" icon={<Cpu size={14} aria-hidden />} percent={data.cpu_percent} detail={`${data.cpu_count} cores${data.load_avg ? ` · load ${data.load_avg.map((v) => v.toFixed(2)).join(" ")}` : ""}`} />
      <Meter label="Memory" icon={<MemoryStick size={14} aria-hidden />} percent={data.memory.percent} detail={`${formatBytes(data.memory.used)} of ${formatBytes(data.memory.total)}`} />
      {data.disks.map((disk) => (
        <Meter key={disk.path} label={`Disk · ${disk.label}`} icon={<HardDrive size={14} aria-hidden />} percent={disk.percent} detail={`${formatBytes(disk.free)} free of ${formatBytes(disk.total)}`} />
      ))}
      <dl className="facts">
        <div>
          <dt>AgentForge memory</dt>
          <dd>{formatBytes(data.process.rss)}</dd>
        </div>
        <div>
          <dt>Threads</dt>
          <dd>{data.process.threads}</dd>
        </div>
        <div>
          <dt>Running commands</dt>
          <dd>{data.process.children}</dd>
        </div>
        <div>
          <dt>Active tasks</dt>
          <dd>{data.active_runs}</dd>
        </div>
        <div>
          <dt>Uptime</dt>
          <dd>{formatDuration(data.process.uptime_s)}</dd>
        </div>
        {status?.command_sandbox === "none" && (
          <div>
            <dt>Command sandbox</dt>
            <dd>None: commands run as your user</dd>
          </div>
        )}
      </dl>
    </div>
  );
}
