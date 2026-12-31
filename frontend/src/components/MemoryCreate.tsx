import { useState } from "react";
import { api, errorMessage } from "../api/client";
import { Drawer } from "./Drawer";
import { draftProblems, EMPTY_DRAFT, MemoryForm, toInput, type MemoryDraft } from "./MemoryForm";

type Props = {
  isOpen: boolean;
  workspace: string;
  onClose: () => void;
  onCreated: () => Promise<void>;
};

/** Drawer to add a memory by hand; it is active at once (the user wrote it). */
export function MemoryCreate({ isOpen, workspace, onClose, onCreated }: Props) {
  const [draft, setDraft] = useState<MemoryDraft>(EMPTY_DRAFT);
  const [triedSave, setTriedSave] = useState(false);
  const [isSaving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isShared, setShared] = useState(false);

  const close = () => {
    setDraft(EMPTY_DRAFT);
    setShared(false);
    setTriedSave(false);
    setError(null);
    onClose();
  };

  const save = async () => {
    setTriedSave(true);
    if (Object.keys(draftProblems(draft)).length > 0) return;
    setSaving(true);
    setError(null);
    try {
      await api.createMemory(workspace, { ...toInput(draft), shared: isShared });
      await onCreated();
      close();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Drawer
      isOpen={isOpen}
      title="New memory"
      description="Something every task in this workspace should know. Agents see it in their brief."
      onClose={close}
      onSubmit={() => void save()}
      footer={
        <>
          <button type="button" className="btn btn--ghost" onClick={close}>
            Cancel
          </button>
          <button type="submit" className="btn btn--primary" disabled={isSaving}>
            {isSaving ? "Saving…" : "Save memory"}
          </button>
        </>
      }
    >
      {error && (
        <p dir="auto" className="notice notice--error" role="alert">
          {error}
        </p>
      )}
      <MemoryForm draft={draft} onChange={setDraft} showProblems={triedSave} />
      <label className="check">
        <input type="checkbox" checked={isShared} onChange={(e) => setShared(e.target.checked)} />
        <span className="check__label">Share with the project</span>
        <span className="check__hint">
          Agents see it in every folder of this project, also on your teammates’ devices.
        </span>
      </label>
    </Drawer>
  );
}
