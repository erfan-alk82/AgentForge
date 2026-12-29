import { useId, useState } from "react";
import { CircleDot, X } from "lucide-react";
import type { IssueRef } from "../api/types";
import { issueName, parseIssueRef } from "../lib/issues";

const MAX_ISSUES = 5;

type Props = { issues: IssueRef[]; onChange: (issues: IssueRef[]) => void };

/** Issues the task is about: paste an address, or type owner/name#12. */
export function IssuePicker({ issues, onChange }: Props) {
  const id = useId();
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);

  const add = () => {
    const found = parseIssueRef(text);
    if (!found) {
      setError("Paste an issue's address, or type owner/name#12.");
      return;
    }
    if (!issues.some((i) => issueName(i) === issueName(found))) {
      onChange([...issues, found].slice(0, MAX_ISSUES));
    }
    setText("");
    setError(null);
  };

  return (
    <div className="field">
      <label className="field__label" htmlFor={id}>
        GitHub issues
      </label>
      {issues.length > 0 && (
        <ul className="tool-list">
          {issues.map((issue) => (
            <li key={issueName(issue)}>
              <CircleDot size={14} aria-hidden />
              <span className="mono">{issueName(issue)}</span>
              <button
                type="button"
                className="icon-btn"
                aria-label={`Remove ${issueName(issue)}`}
                onClick={() => onChange(issues.filter((i) => i !== issue))}
              >
                <X size={14} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="form-actions">
        <input
          id={id}
          className="input mono"
          value={text}
          placeholder="Issue address or owner/name#12"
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
        <button type="button" className="btn" onClick={add} disabled={!text.trim()}>
          Add issue
        </button>
      </div>
      {error && (
        <span className="field__error" role="alert">
          {error}
        </span>
      )}
    </div>
  );
}
