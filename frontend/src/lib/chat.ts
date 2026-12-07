export type MessagePart =
  | { kind: "text"; text: string }
  | { kind: "code"; text: string; language: string };

/**
 * Split a chat reply into prose and fenced code blocks (```lang … ```).
 * An unclosed fence (a reply cut short) still becomes a code block.
 */
export function splitMessage(text: string): MessagePart[] {
  const parts: MessagePart[] = [];
  const fence = /```([\w.+-]*)[^\n]*\n([\s\S]*?)(?:```|$)/g;
  let last = 0;
  for (const match of text.matchAll(fence)) {
    const start = match.index ?? 0;
    const before = text.slice(last, start).trim();
    if (before) parts.push({ kind: "text", text: before });
    const code = (match[2] ?? "").replace(/\n$/, "");
    parts.push({ kind: "code", language: match[1] ?? "", text: code });
    last = start + match[0].length;
  }
  const rest = text.slice(last).trim();
  if (rest) parts.push({ kind: "text", text: rest });
  return parts;
}
