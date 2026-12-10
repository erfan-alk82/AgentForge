import type { InboxItem } from "../api/types";

/** What an approval asks for, in a few words: "Run command", "npm test". */
export function describeRequest(item: Pick<InboxItem, "tool" | "arguments">): {
  verb: string;
  target: string;
} {
  const args = item.arguments;
  const text = (key: string) => (typeof args[key] === "string" ? (args[key] as string) : "");
  switch (item.tool) {
    case "run_command":
      return { verb: "Run command", target: text("command") };
    case "write_file":
      return { verb: "Write file", target: text("path") };
    case "edit_file":
      return { verb: "Edit file", target: text("path") };
    default:
      if (item.tool.startsWith("mcp_")) return { verb: "MCP tool", target: item.tool.slice(4) };
      return { verb: item.tool, target: "" };
  }
}

/** Next index for keyboard moves through a list, clamped to its ends. */
export function moveIndex(current: number, delta: number, length: number): number {
  if (length === 0) return -1;
  return Math.min(length - 1, Math.max(0, current + delta));
}

/** Selected ids that are still pending (items decided elsewhere drop out). */
export function liveSelection(selected: ReadonlySet<string>, items: readonly InboxItem[]): string[] {
  return items.filter((item) => selected.has(item.id)).map((item) => item.id);
}

/** "Approve 3 actions?\n• Write file a.txt\n• Run command npm test" for the confirm prompt. */
export function batchSummary(verb: "Approve" | "Reject", items: readonly InboxItem[]): string {
  const lines = items.map((item) => {
    const { verb: action, target } = describeRequest(item);
    return `• ${action}${target ? ` ${target}` : ""}`;
  });
  const noun = items.length === 1 ? "action" : "actions";
  return `${verb} ${items.length} ${noun}?\n${lines.join("\n")}`;
}
