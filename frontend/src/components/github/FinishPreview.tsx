import type { ReactNode } from "react";
import type { FinishPlan } from "../../api/types";

/** Exactly what will be committed and sent. Texts are shown as typed, never as markup. */
export function FinishPreview({ plan }: { plan: FinishPlan }) {
  const extras = [
    ["Labels", plan.labels],
    ["Reviewers", plan.reviewers],
    ["Assignees", plan.assignees],
  ].filter(([, names]) => names.length > 0) as [string, string[]][];
  return (
    <>
      <h3 className="finish-preview__title">Preview</h3>
      <p className="finish-preview__route">
        <span className="mono">{plan.repo}</span>
        <span>
          <span className="mono">{plan.head}</span> into <span className="mono">{plan.base}</span>
        </span>
      </p>
      {plan.note && <div dir="auto" className="notice">{plan.note}</div>}
      {plan.steps && plan.steps.length > 0 && (
        <Part title={count(plan.steps.length, "step commit")}>
          {plan.steps.map(([tree, message, files]) => (
            <div key={tree + message}>
              <p className="github-text mono">{message}</p>
              <Lines items={files} />
            </div>
          ))}
        </Part>
      )}
      {plan.files.length > 0 ? (
        <Part title={`Commit, ${count(Math.max(plan.file_count, plan.files.length), "file")}`}>
          <p className="github-text mono">{plan.message}</p>
          <Lines items={plan.files} />
          <Cut total={plan.file_count} shown={plan.files.length} what="files" />
        </Part>
      ) : (
        <Part title="Commit">
          <p>Nothing new: the work is already committed.</p>
        </Part>
      )}
      {plan.commit_count === null && (
        <div className="notice">
          Earlier commits can't be listed: origin/{plan.base} can't be read in this folder.
        </div>
      )}
      {plan.commits.length > 0 && (
        <Part title="Commits already on the branch">
          <Lines items={plan.commits} />
          <Cut total={plan.commit_count ?? 0} shown={plan.commits.length} what="commits" />
        </Part>
      )}
      {plan.open_pull && (
        <Part title={plan.draft ? "Draft pull request" : "Pull request"}>
          <p dir="auto" className="finish-preview__pull">{plan.title}</p>
          <p dir="auto" className="github-text">{plan.body}</p>
          {extras.map(([label, names]) => (
            <p key={label} className="field__hint">
              {label}: {names.join(", ")}
            </p>
          ))}
        </Part>
      )}
      {plan.replies?.length > 0 && (
        <Part title={count(plan.replies.length, "reply", "replies")}>
          {plan.replies.map(([thread, text]) => (
            <p dir="auto" key={thread} className="github-text">
              {text}
            </p>
          ))}
        </Part>
      )}
      {plan.comment && (
        <Part title="Comment on the issue">
          <p dir="auto" className="github-text">{plan.comment}</p>
        </Part>
      )}
    </>
  );
}

const count = (total: number, one: string, many = `${one}s`) =>
  `${total} ${total === 1 ? one : many}`;

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="finish-preview__part">
      <h4 dir="auto" className="field__label">{title}</h4>
      {children}
    </section>
  );
}

function Lines({ items }: { items: string[] }) {
  return (
    <ul className="path-list">
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  );
}

function Cut({ total, shown, what }: { total: number; shown: number; what: string }) {
  if (total <= shown) return null;
  return (
    <p className="notice">
      {total - shown} more {what} are not listed and are included.
    </p>
  );
}
