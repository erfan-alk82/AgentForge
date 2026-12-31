import { useRef, useState } from "react";
import { api, errorMessage } from "../../api/client";
import type { RepoSettings } from "../../api/types";
import { useDiscardGuard } from "../../hooks/useDiscardGuard";
import { focusProblem } from "../../lib/focusProblem";
import {
  BUILT_IN,
  draftProblems,
  fromDraft,
  isSameDraft,
  PROJECT_FALLBACK,
  toDraft,
  type Draft,
} from "../../lib/repositories";
import { Drawer } from "../Drawer";
import { RepoSettingsFields } from "../RepoSettingsFields";

type Props = {
  settings: RepoSettings;
  onClose: () => void;
  onDone: (message: string) => Promise<void>;
};

/** The rules every repository starts from. */
export function ProjectDefaults({ settings, onClose, onDone }: Props) {
  const formRef = useRef<HTMLDivElement>(null);
  const [draft, setDraft] = useState<Draft>(() => toDraft(settings));
  const [wasSubmitted, setSubmitted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setSaving] = useState(false);
  const problems = draftProblems(draft);
  const close = useDiscardGuard(!isSameDraft(draft, toDraft(settings)), onClose, isSaving);

  const save = async () => {
    setSubmitted(true);
    if (Object.keys(problems).length > 0) {
      focusProblem(formRef.current);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await api.setRepositoryDefaults(fromDraft(draft));
      await onDone("Project defaults saved");
    } catch (err) {
      setError(errorMessage(err));
      setSaving(false);
    }
  };

  return (
    <Drawer
      isOpen
      size="lg"
      title="Project defaults"
      description="Used by every repository of this project that does not say otherwise."
      onClose={() => void close()}
      onSubmit={() => void save()}
      footer={
        <>
          {error && (
            <p dir="auto" className="field__error drawer-error" role="alert">
              {error}
            </p>
          )}
          <button type="button" className="btn btn--ghost" onClick={() => void close()}>
            Cancel
          </button>
          <button
            type="submit"
            className="btn btn--primary"
            disabled={isSaving}
            aria-busy={isSaving}
          >
            {isSaving ? "Saving…" : "Save defaults"}
          </button>
        </>
      }
    >
      <div ref={formRef} className="repo-settings">
        <RepoSettingsFields
          draft={draft}
          onChange={setDraft}
          inherited={BUILT_IN}
          fallback={PROJECT_FALLBACK}
          problems={wasSubmitted ? problems : {}}
        />
      </div>
    </Drawer>
  );
}
