/** The parts of a spec file, which is Markdown the backend writes and people may edit. */

export type ListItem = { text: string; depth: number; checked?: boolean };
export type SpecBlock =
  | { kind: "heading"; level: number; text: string }
  | { kind: "list"; isOrdered: boolean; start: number; items: ListItem[] }
  | { kind: "code"; text: string }
  | { kind: "text"; text: string };

const HEADING = /^(#{1,6})\s+(.*)$/;
const ITEM = /^(\s*)(?:([-*])|(\d+)[.)])\s+(?:\[([ xX])\]\s+)?(.*)$/;
const FENCE = /^\s*```/;

/** Splits the text into blocks. Anything it doesn't know stays as text, so nothing is lost. */
export function specBlocks(source: string): SpecBlock[] {
  const lines = source.replace(/\r\n/g, "\n").split("\n");
  const blocks: SpecBlock[] = [];
  let isOpen = false; // whether the next line may continue the last block
  for (let at = 0; at < lines.length; at += 1) {
    const line = lines[at];
    const last = isOpen ? blocks[blocks.length - 1] : undefined;
    if (FENCE.test(line)) {
      const end = lines.findIndex((other, index) => index > at && FENCE.test(other));
      const stop = end === -1 ? lines.length : end;
      blocks.push({ kind: "code", text: lines.slice(at + 1, stop).join("\n") });
      at = stop;
      isOpen = false;
      continue;
    }
    if (!line.trim()) {
      isOpen = false;
      continue;
    }
    const heading = HEADING.exec(line);
    if (heading) {
      blocks.push({ kind: "heading", level: heading[1].length, text: heading[2] });
      isOpen = false;
      continue;
    }
    const found = ITEM.exec(line);
    if (found) {
      const [, indent, bullet, number, mark, text] = found;
      const item: ListItem = {
        text,
        depth: Math.min(3, Math.floor(indent.length / 2)),
        ...(mark === undefined ? {} : { checked: mark !== " " }),
      };
      const isOrdered = !bullet;
      if (last?.kind === "list" && (last.isOrdered === isOrdered || item.depth > 0)) {
        blocks[blocks.length - 1] = { ...last, items: [...last.items, item] };
      } else {
        blocks.push({ kind: "list", isOrdered, start: Number(number ?? 1), items: [item] });
      }
      isOpen = true;
      continue;
    }
    if (last?.kind === "list") {
      const items = [...last.items];
      const end = items[items.length - 1];
      items[items.length - 1] = { ...end, text: `${end.text}\n${line.trim()}` };
      blocks[blocks.length - 1] = { ...last, items };
    } else if (last?.kind === "text") {
      blocks[blocks.length - 1] = { ...last, text: `${last.text}\n${line}` };
    } else {
      blocks.push({ kind: "text", text: line });
    }
    isOpen = true;
  }
  return blocks;
}
