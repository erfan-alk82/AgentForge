import { useEffect, useId, useRef } from "react";
import { confirmAction } from "../../lib/confirm";
import { useKeptState } from "../../lib/persist";

/** The spec's own text, edited in place of the document. */
export function SpecEditor({
  content,
  keepAs,
  isApproved,
  busy,
  onSave,
  onClose,
}: {
  content: string;
  keepAs: string;
  isApproved: boolean;
  busy: boolean;
  onSave: (content: string) => unknown;
  onClose: () => void;
}) {
  const id = useId();
  const [text, setText] = useKeptState(keepAs, content);
  const field = useRef<HTMLTextAreaElement>(null);
  useEffect(() => field.current?.focus({ preventScroll: true }), []);
  const isChanged = text !== content;

  const cancel = async () => {
    if (isChanged) {
      const confirmed = await confirmAction({
        message: "Discard your changes to this spec?",
        confirmLabel: "Discard changes",
        tone: "danger",
      });
      if (!confirmed) return;
      setText(content);
    }
    onClose();
  };

  return (
    <form
      className="stack"
      onSubmit={(event) => {
        event.preventDefault();
        if (isChanged && text.trim()) onSave(text);
      }}
    >
      <div className="field">
        <label className="field__label" htmlFor={`${id}-text`}>
          Spec text
        </label>
        <textarea dir="auto"
          ref={field}
          id={`${id}-text`}
          className="textarea mono spec-editor"
          rows={20}
          maxLength={100_000}
          value={text}
          aria-describedby={`${id}-hint`}
          onChange={(event) => setText(event.target.value)}
        />
        <span className="field__hint" id={`${id}-hint`}>
          Saving commits a new version
          {isApproved ? ", which needs sign-off again" : ""}. The planned tasks stay as they are.
        </span>
      </div>
      <div className="form-actions">
        <button
          className="btn btn--primary"
          type="submit"
          disabled={busy || !isChanged || !text.trim()}
        >
          Save new version
        </button>
        <button className="btn" type="button" disabled={busy} onClick={() => void cancel()}>
          Cancel
        </button>
      </div>
    </form>
  );
}
