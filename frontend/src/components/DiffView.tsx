type LineKind = "add" | "del" | "hunk" | "meta" | "ctx";

function classify(line: string): LineKind {
  if (line.startsWith("+++") || line.startsWith("---")) return "meta";
  if (line.startsWith("@@")) return "hunk";
  if (line.startsWith("+")) return "add";
  if (line.startsWith("-")) return "del";
  return "ctx";
}

const SR_PREFIX: Partial<Record<LineKind, string>> = { add: "Added: ", del: "Removed: " };

/** Unified diff with added/removed lines coloured and announced to screen readers. */
export function DiffView({ diff }: { diff: string }) {
  const lines = diff.split("\n");
  const added = lines.filter((l) => classify(l) === "add").length;
  const removed = lines.filter((l) => classify(l) === "del").length;

  return (
    <div className="diff">
      <p className="diff__stats">
        <span className="diff__stat diff__stat--add">+{added}</span>
        <span className="diff__stat diff__stat--del">−{removed}</span>
        <span className="visually-hidden">
          {added} lines added, {removed} lines removed
        </span>
      </p>
      <pre className="code-block diff__body">
        {lines.map((line, index) => {
          const kind = classify(line);
          const prefix = SR_PREFIX[kind];
          return (
            <span key={index} className={`diff__line diff__line--${kind}`}>
              {prefix && <span className="visually-hidden">{prefix}</span>}
              {line || " "}
            </span>
          );
        })}
      </pre>
    </div>
  );
}
