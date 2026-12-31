import { ArrowDown, ArrowRight, Bot, CheckCircle2, Circle, Loader2, XCircle } from "lucide-react";
import { routeHref } from "../hooks/useHashRoute";
import { agentKey, type AgentState } from "../lib/agents";
import { formatTokens, modelLabel } from "../lib/format";
import { ROLE_LABEL, type AgentRole } from "../lib/plan";
import { layers } from "../lib/workflow";

const ACTIVITY = {
  waiting: { icon: Circle, label: "Waiting" },
  working: { icon: Loader2, label: "Working" },
  done: { icon: CheckCircle2, label: "Done" },
  stopped: { icon: XCircle, label: "Stopped" },
} as const;

type Props = {
  agents: readonly AgentState[];
  workflowName?: string | null;
  /** Hand-offs between steps (node ids) as the run used them. */
  edges?: readonly (readonly [string, string])[];
};

/**
 * Who works on this task, laid out like its workflow: one column per stage,
 * parallel branches stacked, arrows between stages. Each card shows the model,
 * live status, current step and tokens.
 */
export function AgentCards({ agents, workflowName, edges = [] }: Props) {
  if (agents.length === 0) return null;
  const keys = agents.map(agentKey);
  const byKey = new Map(agents.map((a) => [agentKey(a), a]));
  // Runs saved before hand-offs were recorded ran in list order.
  const columns =
    edges.length > 0 || agents.length === 1 ? layers(keys, edges) : keys.map((k) => [k]);
  const isLine = columns.every((column) => column.length === 1) && edges.length < keys.length;
  const nextOf = (key: string) =>
    edges
      .filter(([source]) => source === key)
      .map(([, target]) => byKey.get(target)?.name ?? target);

  return (
    <section className="agents-strip" aria-label="Agents on this task">
      {workflowName && (
        <p className="agents-strip__flow">
          Workflow <strong dir="auto">{workflowName}</strong>
          <span className="field__hint">
            {" "}
            · {agents.length} {agents.length === 1 ? "step" : "steps"}
          </span>
        </p>
      )}
      <ol className="agents-flow">
        {columns.map((column, index) => (
          <li key={column.join("+")} className="agents-flow__stage">
            <ul className="agents-flow__column" aria-label={`Stage ${index + 1}`}>
              {column.map((key) => {
                const agent = byKey.get(key);
                return agent ? (
                  <li key={key}>
                    <AgentCard agent={agent} next={isLine ? [] : nextOf(key)} />
                  </li>
                ) : null;
              })}
            </ul>
            {index < columns.length - 1 && (
              <span className="agents-flow__arrow" aria-hidden>
                <ArrowRight size={16} className="agents-flow__arrow--wide" />
                <ArrowDown size={16} className="agents-flow__arrow--narrow" />
              </span>
            )}
          </li>
        ))}
      </ol>
      <a className="agents-strip__config" href={routeHref.agents}>
        Configure agents
      </a>
    </section>
  );
}

function AgentCard({ agent, next }: { agent: AgentState; next: string[] }) {
  const { icon: Icon, label } = ACTIVITY[agent.activity];
  const role = ROLE_LABEL[agent.role as AgentRole] ?? "Agent";
  return (
    <div className="agent-card" data-activity={agent.activity} data-agent={agent.role}>
      <div className="agent-card__top">
        <span className="agent-badge" data-agent={agent.role}>
          {role}
        </span>
        <span className="agent-card__status">
          <Icon
            size={13}
            aria-hidden
            className={agent.activity === "working" ? "spin" : undefined}
          />
          {label}
        </span>
      </div>
      <span dir="auto" className="agent-card__name">{agent.name}</span>
      {agent.job && <span className="agent-card__job">{agent.job}</span>}
      <span className="agent-card__model">
        <Bot size={12} aria-hidden />
        <span dir="auto">{modelLabel(agent.provider_name, agent.model)}</span>
      </span>
      {agent.currentTitle && <span dir="auto" className="agent-card__task">{agent.currentTitle}</span>}
      {agent.inputTokens + agent.outputTokens > 0 && (
        <span className="agent-card__tokens">
          {formatTokens(agent.inputTokens)} in · {formatTokens(agent.outputTokens)} out
          {agent.turns > 1 && ` · ${agent.turns} turns`}
        </span>
      )}
      {next.length > 0 && (
        <span className="agent-card__next">
          <ArrowRight size={11} aria-hidden /> {next.join(", ")}
        </span>
      )}
    </div>
  );
}
