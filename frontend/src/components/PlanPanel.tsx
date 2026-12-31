import { CheckCircle2, Circle, CircleDot, ListChecks, ShieldCheck, ShieldAlert } from "lucide-react";
import { ROLE_LABEL, type PlanView, type StepStatus } from "../lib/plan";

const STATUS_ICON = { pending: Circle, active: CircleDot, done: CheckCircle2 } as const;
const STATUS_LABEL: Record<StepStatus, string> = {
  pending: "Not started",
  active: "In progress",
  done: "Done",
};

/** The team's plan as a live checklist, with who is working now and the review verdicts. */
export function PlanPanel({ plan }: { plan: PlanView }) {
  const done = plan.steps.filter((s) => s.status === "done").length;
  const lastReview = plan.reviews.at(-1);

  return (
    <section className="plan" aria-labelledby="plan-title">
      <header className="plan__head">
        <h2 className="plan__title" id="plan-title">
          <ListChecks size={16} aria-hidden /> Plan
        </h2>
        <span className="plan__progress" aria-label={`${done} of ${plan.steps.length} steps done`}>
          {done}/{plan.steps.length}
        </span>
      </header>
      {plan.activeAgent && (
        <p className="plan__active" role="status">
          <span dir="auto" className="agent-badge" data-agent={plan.activeAgent.role}>
            {ROLE_LABEL[plan.activeAgent.role]}
          </span>{" "}
          <span dir="auto">{plan.activeAgent.title}</span>
        </p>
      )}
      {plan.isFallback && (
        <p className="field__hint">The planner's output was unusable, so the task runs as one step.</p>
      )}
      <ol className="plan__steps">
        {plan.steps.map((step, index) => {
          const Icon = STATUS_ICON[step.status];
          return (
            <li key={index} className="plan__step" data-status={step.status}>
              <Icon size={16} aria-hidden className="plan__icon" />
              <div className="plan__body">
                <span className="plan__step-title">
                  {step.title}
                  <span className="visually-hidden">, {STATUS_LABEL[step.status]}</span>
                </span>
                {step.detail && step.status !== "done" && (
                  <span dir="auto" className="plan__detail">{step.detail}</span>
                )}
                {step.summary && <span dir="auto" className="plan__detail">{step.summary}</span>}
              </div>
            </li>
          );
        })}
      </ol>
      {lastReview && (
        <div className="plan__review" data-verdict={lastReview.verdict}>
          {lastReview.verdict === "approve" ? (
            <ShieldCheck size={16} aria-hidden />
          ) : (
            <ShieldAlert size={16} aria-hidden />
          )}
          <div>
            <strong>
              {lastReview.verdict === "approve" ? "Reviewer approved" : "Reviewer requested changes"}
            </strong>
            {plan.reviews.length > 1 && <span className="field__hint"> · round {plan.reviews.length}</span>}
            {lastReview.summary && <p dir="auto" className="plan__detail">{lastReview.summary}</p>}
          </div>
        </div>
      )}
    </section>
  );
}
