import { useId, useRef, useState } from "react";
import { CircleDot, X } from "lucide-react";
import type { IssueRef } from "../api/types";
import { issueName, parseIssueRef } from "../lib/issues";

const MAX_ISSUES = 5;

type Props = { issues: IssueRef[]; onChange: (issues: IssueRef[]) => void };

/** Issues the task is about: paste an address, or type owner/name#12. */
export function IssuePicker({ issues, onChange }: Props) {
  const id = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [isOpen, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const isFull = issues.length >= MAX_ISSUES;

  const add = () => {
    const found = parseIssueRef(text);
    const problem = !found
      ? "Paste an issue’s address, or type owner/name#12."
      : issues.some((i) => issueName(i) === issueName(found))
        ? "This issue is already added."
        : null;
    setError(problem);
    inputRef.current?.focus();
    if (!found || problem) return;
    onChange([...issues, found]);
    setText("");
  };

  return (
    <div className="issue-picker">
      {issues.length > 0 && (
        <ul className="attach__chips" aria-label="Issues of this task">
          {issues.map((issue) => (
            <li key={issueName(issue)} className="attach-chip">
              <CircleDot size={13} aria-hidden />
              <span className="attach-chip__label mono">{issueName(issue)}</span>
              <button
                type="button"
                className="attach-chip__remove"
                aria-label={`Remove ${issueName(issue)}`}
                onClick={() => onChange(issues.filter((i) => i !== issue))}
              >
                <X size={12} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      {!isOpen && !isFull && (
        <button type="button" className="attach__btn" onClick={() => setOpen(true)}>
          <CircleDot size={15} aria-hidden /> {issues.length > 0 ? "Another issue" : "GitHub issue"}
        </button>
      )}
      {isFull && <p className="attach__limits">A task takes up to {MAX_ISSUES} issues.</p>}
      {isOpen && !isFull && (
        <div className="field">
          <label className="field__label" htmlFor={id}>
            Issue address or owner/name#12
          </label>
          <div className="issue-picker__row">
            <input
              ref={inputRef}
              id={id}
              className="input mono"
              value={text}
              autoFocus
              aria-invalid={Boolean(error)}
              aria-describedby={error ? `${id}-error` : undefined}
              onChange={(e) => {
                setText(e.target.value);
                setError(null);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  add();
                }
              }}
            />
            <button type="button" className="btn" onClick={add}>
              Add issue
            </button>
          </div>
          {error && (
            <span dir="auto" className="field__error" id={`${id}-error`} role="alert">
              {error}
            </span>
          )}
        </div>
      )}
    </div>
  );
}
