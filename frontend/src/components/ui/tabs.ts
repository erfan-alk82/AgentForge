import type { KeyboardEvent } from "react";

/**
 * The props of one tab in a `role="tablist"`: one tab stop for the whole list, arrow keys
 * and Home/End to move, and moving selects. The panel is `panel-<value>`.
 */
export function tabProps<T extends string>(
  values: readonly T[],
  value: T,
  selected: T,
  select: (next: T) => void,
) {
  return {
    type: "button" as const,
    role: "tab",
    id: `tab-${value}`,
    "aria-controls": `panel-${value}`,
    "aria-selected": value === selected,
    tabIndex: value === selected ? 0 : -1,
    onClick: () => select(value),
    onKeyDown: (event: KeyboardEvent<HTMLButtonElement>) => {
      const at = values.indexOf(value);
      const to: Record<string, number> = {
        ArrowRight: (at + 1) % values.length,
        ArrowLeft: (at - 1 + values.length) % values.length,
        Home: 0,
        End: values.length - 1,
      };
      if (!(event.key in to)) return;
      event.preventDefault();
      const next = values[to[event.key]];
      select(next);
      const list = event.currentTarget.closest('[role="tablist"]');
      list?.querySelector<HTMLElement>(`#tab-${next}`)?.focus();
    },
  };
}
