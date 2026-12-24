import { useId, useState } from "react";
import { XCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { SkillPreview, SkillSuggestion } from "../api/types";
import { useResource } from "../hooks/useResource";
import { PreviewDrawer } from "./SkillMarketplace";

/** Skills that fit this workspace's stack. Silent when there are none, or on failure. */
export function SkillSuggestions({ workspaceId }: { workspaceId: string }) {
  const id = useId();
  const suggestions = useResource(() => api.skillSuggestions(workspaceId));
  const [preview, setPreview] = useState<SkillPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const review = (s: SkillSuggestion) =>
    void run(async () => setPreview(await api.previewSkill(s.name, s.source)));

  const dismiss = (s: SkillSuggestion) =>
    void run(async () => {
      await api.dismissSkillSuggestion(workspaceId, s.source, s.name);
      await suggestions.reload();
    });

  const list = suggestions.data ?? [];
  if (list.length === 0 && !preview) return null;
  return (
    <section className="panel stack" aria-labelledby={id}>
      <h3 className="panel__title" id={id}>
        Suggested skills
      </h3>
      {error && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {error}
        </div>
      )}
      <ul className="provider-list">
        {list.map((s) => (
          <li key={`${s.source}/${s.name}`} className="provider-row">
            <div>
              <div className="provider-row__name">{s.name}</div>
              <div className="provider-row__meta">
                <span>Because {s.reason}</span>
                <span>From {s.source}</span>
              </div>
            </div>
            <div className="provider-row__actions">
              <button
                type="button"
                className="btn"
                aria-label={`Review ${s.name}`}
                disabled={busy}
                onClick={() => review(s)}
              >
                Review
              </button>
              <button
                type="button"
                className="btn btn--ghost"
                aria-label={`Dismiss ${s.name}`}
                disabled={busy}
                onClick={() => dismiss(s)}
              >
                Dismiss
              </button>
            </div>
          </li>
        ))}
      </ul>
      <PreviewDrawer
        preview={preview}
        sourceName={preview?.source ?? ""}
        canPin={false}
        onClose={() => setPreview(null)}
        onInstalled={async () => {
          setPreview(null);
          await suggestions.reload();
        }}
      />
    </section>
  );
}
