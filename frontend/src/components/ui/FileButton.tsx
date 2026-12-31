import { useRef, type ReactNode } from "react";
import { Upload } from "lucide-react";

type Props = {
  /** What the button does, e.g. "Open a file". */
  children: ReactNode;
  /** File types to offer, as in <input dir="auto" accept>. */
  accept?: string;
  disabled?: boolean;
  onPick: (file: File) => void;
};

/** Picks one file with a normal button instead of the browser's own file field. */
export function FileButton({ children, accept, disabled = false, onPick }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  return (
    <span className="file-button">
      <input
        ref={inputRef}
        type="file"
        className="visually-hidden"
        tabIndex={-1}
        aria-hidden
        accept={accept}
        disabled={disabled}
        onChange={(event) => {
          const file = event.target.files?.[0];
          // Cleared so that choosing the same file again works.
          event.target.value = "";
          if (file) onPick(file);
        }}
      />
      <button
        type="button"
        className="btn"
        disabled={disabled}
        onClick={() => inputRef.current?.click()}
      >
        <Upload size={15} aria-hidden /> {children}
      </button>
    </span>
  );
}
