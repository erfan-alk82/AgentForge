import { X } from "lucide-react";

/** Clears the search input right before it and puts focus back there. */
export function ClearButton({ value, onClear }: { value: string; onClear: () => void }) {
  if (!value) return null;
  return (
    <button
      type="button"
      className="clear-btn"
      aria-label="Clear search"
      title="Clear search"
      onClick={(event) => {
        const input = event.currentTarget.previousElementSibling;
        onClear();
        if (input instanceof HTMLElement) input.focus();
      }}
    >
      <X size={14} aria-hidden />
    </button>
  );
}
