import { useId, useState, type FormEvent } from "react";
import { api, errorMessage } from "../api/client";
import type { ReviewDraft } from "../api/types";
import { useResource } from "../hooks/useResource";
import { toast } from "../lib/toast";
import { Select } from "./ui/Select";

/** A reviewer reads a pull request; its findings are posted only after the person read them. */
export function ReviewPull({ repo }: { repo: string }) {
  const id = useId();
  const providers = useResource(api.listProviders);
  const [chosen, setProvider] = useState("");
  const list = Array.isArray(providers.data) ? providers.data : [];
  const provider = chosen || (list[0]?.id ?? "");
  const [number, setNumber] = useState("");
  const [draft, setDraft] = useState<ReviewDraft | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const step = async (action: () => Promise<void>) => {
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
  const read = (event: FormEvent) => {
    event.preventDefault();
    setDraft(null);
    void step(async () => setDraft(await api.draftReview(repo, Number(number), provider)));
  };
  const post = (found: ReviewDraft) =>
    step(async () => {
      await api.postReview(repo, found.number, found.sha, found.body);
      setDraft(null);
      toast("Review posted as a comment");
    });

  return (
    <section className="panel stack" aria-label="Review a pull request">
      <h2 className="panel__title">Review a pull request</h2>
      <p className="field__hint">
        The reviewer reads the changes as text. Nothing is run, and nothing is approved or merged.
      </p>
      <form className="stack" onSubmit={read}>
        <div className="field">
          <label className="field__label" htmlFor={`${id}-number`}>
            Pull request number
          </label>
          <input dir="auto"
            id={`${id}-number`}
            className="input"
            inputMode="numeric"
            value={number}
            onChange={(e) => setNumber(e.target.value.replace(/\D/g, ""))}
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor={`${id}-provider`}>
            AI provider
          </label>
          <Select
            id={`${id}-provider`}
            value={provider}
            options={list.map((p) => ({ value: p.id, label: p.name }))}
            onChange={setProvider}
          />
        </div>
        <div className="form-actions">
          <button
            type="submit"
            className="btn"
            disabled={busy || !number || !provider}
            aria-busy={busy}
          >
            Review
          </button>
        </div>
      </form>
      {error && (
        <div className="notice notice--error" role="alert">
          {error}
        </div>
      )}
      {draft && (
        <div className="stack">
          <p className="github-text">
            #{draft.number} {draft.title}
            {draft.from_fork && " (from a fork)"}
          </p>
          {draft.left_out.length > 0 && (
            <p className="field__hint">Not read: {draft.left_out.join(", ")}</p>
          )}
          <label className="field">
            <span className="field__label">Findings to post</span>
            <textarea dir="auto"
              className="textarea"
              rows={10}
              value={draft.body}
              onChange={(e) => setDraft({ ...draft, body: e.target.value })}
            />
          </label>
          <div className="form-actions">
            <button
              type="button"
              className="btn btn--primary"
              disabled={busy || !draft.body.trim()}
              onClick={() => void post(draft)}
            >
              Post as a comment
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
