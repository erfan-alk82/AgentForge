import type { RoutingReport } from "../api/types";
import { formatTokens } from "../lib/format";
import { formatAmount } from "../lib/limits";

const KIND_LABEL: Record<string, string> = {
  "": "Other tasks",
  tests: "Test-only change",
  single_file: "One file with tests",
  untested_file: "One file without tests",
  one_module: "Several files, one module",
  many_files: "Many files, one module",
  cross_module: "Cross-module change",
  unplanned: "No files named",
};

const TIER_LABEL: Record<string, string> = {
  default: "Agent's model",
  local: "Local",
  economy: "Low cost",
  mid: "Mid",
  strong: "Top",
};

const money = (value: number | null) => (value === null ? "unknown" : formatAmount(value, "USD"));
const kindName = (kind: string) => KIND_LABEL[kind] ?? kind;
const tierName = (tier: string) => TIER_LABEL[tier] ?? tier;

/** Which tier succeeded for which kind of task, and at what cost (Monitoring page). */
export function RoutingPanel({ data }: { data: RoutingReport }) {
  const { totals, rows, suggestions } = data;
  return (
    <section className="panel stack" aria-labelledby="routing-title">
      <div>
        <h2 className="panel__title" id="routing-title">
          Success and cost by model tier
        </h2>
        {totals.tasks > 0 && (
          <p className="field__hint">
            {totals.completed} of {totals.tasks} {totals.tasks === 1 ? "task" : "tasks"} completed ·
            total cost {money(totals.cost)} · per completed task {money(totals.cost_per_completed)}
          </p>
        )}
      </div>
      {rows.length === 0 ? (
        <p className="field__hint">Nothing recorded yet. Finished and failed tasks show up here.</p>
      ) : (
        <div className="table-scroll" role="region" aria-label="Success and cost by kind of task and tier" tabIndex={0}>
          <table className="data-table data-table--wide">
            <thead>
              <tr>
                <th scope="col">Kind of task</th>
                <th scope="col" className="data-table__text">
                  Tier
                </th>
                <th scope="col">Passed</th>
                <th scope="col">Attempts</th>
                <th scope="col">Tokens</th>
                <th scope="col">Cost</th>
                <th scope="col">Per completed task</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={`${row.kind}:${row.tier}`}>
                  <th dir="auto" scope="row">{kindName(row.kind)}</th>
                  <td className="data-table__text">
                    {tierName(row.tier)}
                    {row.models.length > 0 && (
                      <span className="field__hint"> · {row.models.join(", ")}</span>
                    )}
                  </td>
                  <td>
                    {row.passed} of {row.tasks}
                    <span className="field__hint"> · {row.checked} checked</span>
                  </td>
                  <td>{row.attempts}</td>
                  <td>{formatTokens(row.input_tokens + row.output_tokens)}</td>
                  <td>{money(row.cost)}</td>
                  <td>{row.cost_per_completed === null ? "—" : money(row.cost_per_completed)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {suggestions.length > 0 && (
        <div>
          <h3 className="section-title">Suggested default tiers</h3>
          <ul className="tl-issues">
            {suggestions.map((s) => (
              <li key={s.kind}>
                {kindName(s.kind)}: consider {tierName(s.suggested)} instead of {tierName(s.current)}. {s.reason}
              </li>
            ))}
          </ul>
          <p className="field__hint">Nothing changes by itself. You can choose a task's tier on the task board.</p>
        </div>
      )}
    </section>
  );
}
