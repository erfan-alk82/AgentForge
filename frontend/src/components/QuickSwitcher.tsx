import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { MessagesSquare, Plus, Search } from "lucide-react";
import type { Run } from "../api/types";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { firstLine } from "../lib/format";
import { ALL_NAV } from "../lib/nav";

type Option = { key: string; label: string; detail: string; href: string };

const MAX_RESULTS = 12;

const PAGES: Option[] = [
  { key: "new", label: "New task", detail: "Page", href: routeHref.newTask },
  ...ALL_NAV.map((item) => ({ key: item.route, label: item.label, detail: "Page", href: item.href })),
];

/** Pages and tasks matching `query`, pages first. */
export function findOptions(query: string, runs: readonly Run[]): Option[] {
  const needle = query.trim().toLowerCase();
  if (!needle) return PAGES;
  const pages = PAGES.filter((page) => page.label.toLowerCase().includes(needle));
  const tasks = runs
    .filter((run) => run.task.toLowerCase().includes(needle))
    .map((run) => ({
      key: `run-${run.id}`,
      label: firstLine(run.task),
      detail: "Task",
      href: routeHref.run(run.id),
    }));
  return [...pages, ...tasks].slice(0, MAX_RESULTS);
}

/** "Jump to…": a search button in the header and a dialog on Ctrl+K / ⌘K. */
export function QuickSwitcher({ runs }: { runs: readonly Run[] }) {
  const id = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [isOpen, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);

  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.key.toLowerCase() !== "k" || !(event.ctrlKey || event.metaKey)) return;
      // Leave the shortcut alone while another dialog or drawer is open.
      if (document.querySelector("dialog[open]")) return;
      event.preventDefault();
      setOpen(true);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!isOpen || !dialog || dialog.open) return;
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    dialog.querySelector("input")?.focus();
  }, [isOpen]);

  const close = () => {
    const dialog = dialogRef.current;
    if (dialog && typeof dialog.close === "function") dialog.close();
    setOpen(false);
    setQuery("");
    setActive(0);
  };

  const options = isOpen ? findOptions(query, runs) : [];
  const index = Math.min(active, Math.max(options.length - 1, 0));
  const optionId = (i: number) => `${id}-option-${i}`;

  const go = (option: Option) => {
    close();
    navigate(option.href);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.nativeEvent.isComposing) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (options.length === 0) return;
      const step = event.key === "ArrowDown" ? 1 : -1;
      const next = (index + step + options.length) % options.length;
      setActive(next);
      document.getElementById(optionId(next))?.scrollIntoView?.({ block: "nearest" });
    } else if (event.key === "Enter") {
      event.preventDefault();
      const option = options[index];
      if (option) go(option);
    }
  };

  return (
    <>
      <button
        type="button"
        className="quick-trigger"
        aria-label="Jump to…"
        onClick={() => setOpen(true)}
      >
        <Search size={16} aria-hidden />
        <span className="quick-trigger__label">Jump to…</span>
        <kbd aria-hidden>Ctrl K</kbd>
      </button>
      {isOpen && (
        <dialog
          ref={dialogRef}
          className="quick"
          aria-label="Jump to a page or task"
          onCancel={(event) => {
            event.preventDefault();
            close();
          }}
          onClick={(event) => {
            if (event.target === event.currentTarget) close();
          }}
        >
          <div className="quick__field">
            <Search size={18} aria-hidden />
            <input
              className="quick__input"
              role="combobox"
              aria-label="Search pages and tasks"
              aria-expanded="true"
              aria-autocomplete="list"
              aria-controls={`${id}-list`}
              aria-activedescendant={options.length ? optionId(index) : undefined}
              placeholder="Search pages and tasks"
              value={query}
              autoComplete="off"
              spellCheck={false}
              onChange={(event) => {
                setQuery(event.target.value);
                setActive(0);
              }}
              onKeyDown={onKeyDown}
            />
            <kbd aria-hidden>Esc</kbd>
          </div>
          <ul className="quick__list" id={`${id}-list`} role="listbox" aria-label="Results">
            {options.map((option, i) => (
              <li
                key={option.key}
                id={optionId(i)}
                className="quick__option"
                role="option"
                aria-selected={i === index}
                onMouseMove={() => setActive(i)}
                onClick={() => go(option)}
              >
                {option.key === "new" ? (
                  <Plus size={16} aria-hidden />
                ) : option.detail === "Task" ? (
                  <MessagesSquare size={16} aria-hidden />
                ) : (
                  <Search size={16} aria-hidden />
                )}
                <span dir="auto" className="quick__label">{option.label}</span>
                <span dir="auto" className="quick__detail">{option.detail}</span>
              </li>
            ))}
          </ul>
          {options.length === 0 && (
            <p className="quick__empty" role="status">
              Nothing matches “{query}”.
            </p>
          )}
        </dialog>
      )}
    </>
  );
}
