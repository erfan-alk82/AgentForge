import { useCallback, useEffect, useState } from "react";
import { api, errorMessage } from "../api/client";
import type { ProjectTask, PullRequestPreview, PullRequestTarget } from "../api/types";
import { toast } from "../lib/toast";
import { Drawer } from "./Drawer";
import { LoadingState } from "./States";

type Props = {
  task: ProjectTask;
  onClose: () => void;
  /** Called after GitHub accepted the pull request. */
  onPublished: () => unknown;
};

const FIELDS = [
  { name: "repo", label: "Repository", placeholder: "owner/name" },
  { name: "head", label: "Branch to merge", placeholder: "Chosen by AgentForge" },
  { name: "base", label: "Into", placeholder: "The default branch" },
] as const;

const NO_TARGET = { repo: "", head: "", base: "" };

/** The exact pull request that would be sent. Confirming it is the approval. */
export function PullRequestDrawer({ task, onClose, onPublished }: Props) {
  const [target, setTarget] = useState(NO_TARGET);
  const [preview, setPreview] = useState<PullRequestPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<"loading" | "sending" | null>("loading");

  const load = useCallback(
    async (wanted: PullRequestTarget) => {
      setBusy("loading");
      setError(null);
      try {
        const found = await api.previewPullRequest(task.id, wanted);
        setPreview(found);
        setTarget({ repo: found.repo, head: found.head, base: found.base });
      } catch (err) {
        setPreview(null);
        setError(errorMessage(err));
      } finally {
        setBusy(null);
      }
    },
    [task.id],
  );

  useEffect(() => {
    void load({});
  }, [load]);

  // What is shown must be what is sent, so an edited field needs a new preview first.
  const isStale =
    !preview || FIELDS.some(({ name }) => target[name].trim() !== preview[name]);

  const send = async () => {
    if (!preview || isStale) return;
    setBusy("sending");
    setError(null);
    try {
      const { repo, head, base, digest } = preview;
      const sent = await api.publishPullRequest(task.id, { repo, head, base, digest });
      toast(`Pull request #${sent.number} ${sent.updated ? "updated" : "opened"}`);
      await onPublished();
      onClose();
    } catch (err) {
      setError(errorMessage(err));
      setBusy(null);
    }
  };

  const refresh = () => {
    const entries = Object.entries(target).map(([name, value]) => [name, value.trim()]);
    void load(Object.fromEntries(entries.filter(([, value]) => value)));
  };

  return (
    <Drawer
      isOpen
      size="lg"
      title="Pull request"
      description={`${task.title}. Nothing is sent to GitHub until you confirm below.`}
      onClose={onClose}
      footer={
        <>
          <button className="btn btn--ghost" type="button" onClick={onClose}>
            Cancel
          </button>
          <button className="btn" type="button" disabled={busy !== null} onClick={refresh}>
            Refresh preview
          </button>
          <button
            className="btn btn--primary"
            type="button"
            disabled={busy !== null || isStale}
            aria-busy={busy === "sending"}
            onClick={() => void send()}
          >
            {busy === "sending"
              ? "Sending…"
              : preview?.number
                ? `Update pull request #${preview.number}`
                : "Open pull request"}
          </button>
        </>
      }
    >
      {FIELDS.map(({ name, label, placeholder }) => (
        <label className="field" key={name}>
          <span dir="auto" className="field__label">{label}</span>
          <input
            className="input mono"
            value={target[name]}
            maxLength={200}
            spellCheck={false}
            autoCapitalize="off"
            placeholder={placeholder}
            onChange={(event) => setTarget({ ...target, [name]: event.target.value })}
          />
        </label>
      ))}
      {error && (
        <p dir="auto" className="field__error" role="alert">
          {error}
        </p>
      )}
      {busy === "loading" && <LoadingState label="Writing the description…" />}
      {preview && busy !== "loading" && (
        <div>
          <h3 dir="auto" className="section-title">{preview.title}</h3>
          <pre className="code-block" tabIndex={0} aria-label="Pull request description">
            {preview.body}
          </pre>
        </div>
      )}
    </Drawer>
  );
}
