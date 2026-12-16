import { History } from "lucide-react";

/** Past trouble with the file a pending change touches, as reported by projectmem. */
export function MemoryWarnings({ warnings }: { warnings: readonly string[] }) {
  if (warnings.length === 0) return null;
  return (
    <div className="memory-warnings">
      <p className="memory-warnings__title">
        <History size={14} aria-hidden /> Project memory has warnings about this file
      </p>
      {warnings.map((text, index) => (
        <pre key={index}>{text}</pre>
      ))}
    </div>
  );
}
