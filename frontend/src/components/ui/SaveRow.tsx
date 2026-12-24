import { Check } from "lucide-react";

export type SaveStatus = "idle" | "saving" | "saved";

type Props = {
  status: SaveStatus;
  isDirty: boolean;
  label: string;
  /** Said once the change is stored. */
  savedMessage?: string;
};

/** The submit button of a settings form: enabled only when there is something to save. */
export function SaveRow({ status, isDirty, label, savedMessage = "Saved." }: Props) {
  return (
    <div className="form-actions">
      <button
        className="btn btn--primary"
        type="submit"
        disabled={!isDirty || status === "saving"}
        aria-busy={status === "saving"}
      >
        {status === "saving" ? "Saving…" : label}
      </button>
      <span role="status" className="field__hint save-row__status">
        {status === "saved" && !isDirty && (
          <>
            <Check size={14} aria-hidden /> {savedMessage}
          </>
        )}
      </span>
    </div>
  );
}
