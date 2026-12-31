import { useId, useState, type FormEvent } from "react";
import { Search } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Recalled } from "../api/types";
import { KIND_LABEL, parsePaths } from "../lib/memory";

type Props = {
  workspace: string;
  onOpen: (id: string) => void;
};

/** Shows what an agent would be given for a task: the same ranking and budget. */
export function MemoryRecall({ workspace, onOpen }: Props) {
  const id = useId();
  const [text, setText] = useState("");
  const [files, setFiles] = useState("");
  const [results, setResults] = useState<Recalled[] | null>(null);
  const [isBusy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim() && !files.trim()) return;
    setBusy(true);
    setError(null);
    try {
      setResults(await api.previewRecall(workspace, text, parsePaths(files)));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="memory-recall" aria-labelledby={`${id}-title`}>
      <h2 className="memory-recall__title" id={`${id}-title`}>
        What would an agent recall?
      </h2>
      <p className="field__hint">
        Type a task the way you would start one. Agents get these items in their brief, best
        first, within a token budget.
      </p>
      <form className="memory-recall__form" onSubmit={handleSubmit}>
        <label className="visually-hidden" htmlFor={`${id}-text`}>
          Task
        </label>
        <input
          id={`${id}-text`}
          className="input"
          value={text}
          placeholder="Add refresh tokens to the login flow"
          onChange={(e) => setText(e.target.value)}
        />
        <label className="visually-hidden" htmlFor={`${id}-files`}>
          Files (optional)
        </label>
        <input
          id={`${id}-files`}
          className="input mono"
          value={files}
          placeholder="Files, optional: src/auth.py"
          onChange={(e) => setFiles(e.target.value)}
        />
        <button type="submit" className="btn" disabled={isBusy || (!text.trim() && !files.trim())}>
          <Search size={14} aria-hidden /> {isBusy ? "Recalling…" : "Preview"}
        </button>
      </form>
      {error && (
        <p dir="auto" className="field__error" role="alert">
          {error}
        </p>
      )}
      <div aria-live="polite">
        {results?.length === 0 && (
          <p className="field__hint">Nothing recorded matches; the agent would start fresh.</p>
        )}
        {results && results.length > 0 && (
          <ol className="memory-recall__list">
            {results.map((r) => (
              <li key={r.item.id}>
                <button type="button" className="memory-recall__item" onClick={() => onOpen(r.item.id)}>
                  <span dir="auto" className="memory-kind" data-kind={r.item.kind}>
                    {KIND_LABEL[r.item.kind]}
                  </span>
                  <span dir="auto" className="memory-recall__name">{r.item.title}</span>
                  <span dir="auto" className="field__hint">{r.reason}</span>
                </button>
              </li>
            ))}
          </ol>
        )}
      </div>
    </section>
  );
}
