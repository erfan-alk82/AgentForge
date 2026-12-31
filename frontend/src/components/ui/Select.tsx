import {
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
} from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown } from "lucide-react";

export type SelectOption = {
  value: string;
  label: string;
  disabled?: boolean;
};

type Props = {
  id?: string;
  value: string;
  options: readonly SelectOption[];
  onChange: (value: string) => void;
  disabled?: boolean;
  className?: string;
  /** Shown when the value matches no option. */
  placeholder?: string;
  "aria-label"?: string;
  "aria-labelledby"?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
};

/**
 * A single-choice dropdown with a styled menu that matches the app theme.
 * Works as a combobox button (keyboard, typeahead, ARIA) and portals the
 * menu into the closest dialog or body so it is never clipped.
 */
export function Select({
  id,
  value,
  options,
  onChange,
  disabled = false,
  className,
  placeholder = "",
  "aria-label": ariaLabel,
  "aria-labelledby": ariaLabelledBy,
  "aria-describedby": ariaDescribedBy,
  "aria-invalid": ariaInvalid,
}: Props) {
  const listId = useId();
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLUListElement>(null);
  const typeahead = useRef({ text: "", at: 0 });
  const [isOpen, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [menuStyle, setMenuStyle] = useState<CSSProperties | null>(null);

  const selectedIndex = useMemo(
    () => options.findIndex((option) => option.value === value),
    [options, value],
  );
  const selected = selectedIndex >= 0 ? options[selectedIndex] : undefined;

  /** The next enabled option from `from` in `delta` direction, wrapping around. */
  const findEnabled = (from: number, delta: number, includeCurrent = false) => {
    const count = options.length;
    if (count === 0) return -1;
    for (let step = includeCurrent ? 0 : 1; step <= count; step++) {
      const index = (((from + delta * step) % count) + count) % count;
      if (!options[index].disabled) return index;
    }
    return from;
  };

  const closeMenu = (restoreFocus = false) => {
    setOpen(false);
    setMenuStyle(null);
    if (restoreFocus) triggerRef.current?.focus();
  };

  const openMenu = () => {
    if (disabled) return;
    const start =
      selectedIndex >= 0 && !options[selectedIndex]?.disabled
        ? selectedIndex
        : findEnabled(selectedIndex, 1);
    setActiveIndex(start);
    setMenuStyle(null);
    setOpen(true);
  };

  const commit = (index: number) => {
    const option = options[index];
    if (!option || option.disabled) return;
    if (option.value !== value) onChange(option.value);
    closeMenu(true);
  };

  useEffect(() => {
    if (!isOpen) return;
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node;
      if (triggerRef.current?.contains(target) || menuRef.current?.contains(target)) return;
      closeMenu();
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [isOpen]);

  useLayoutEffect(() => {
    if (!isOpen) return;
    const position = () => {
      const trigger = triggerRef.current;
      const menu = menuRef.current;
      if (!trigger || !menu) return;
      const rect = trigger.getBoundingClientRect();
      const menuRect = menu.getBoundingClientRect();
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const edge = 8;
      const gap = 4;
      const width = Math.min(Math.max(rect.width, menuRect.width), vw - edge * 2);
      const left = Math.min(Math.max(rect.left, edge), Math.max(edge, vw - width - edge));
      const below = vh - rect.bottom - gap - edge;
      const above = rect.top - gap - edge;
      const placeBelow = below >= Math.min(menuRect.height, 200) || below >= above;
      const maxHeight = Math.max(120, placeBelow ? below : above);
      if (placeBelow) {
        setMenuStyle({ left, top: rect.bottom + gap, width, maxHeight });
      } else {
        setMenuStyle({ left, bottom: vh - rect.top + gap, width, maxHeight });
      }
    };
    position();
    window.addEventListener("resize", position);
    window.addEventListener("scroll", position, true);
    return () => {
      window.removeEventListener("resize", position);
      window.removeEventListener("scroll", position, true);
    };
  }, [isOpen, options.length]);

  useEffect(() => {
    if (!isOpen || activeIndex < 0) return;
    const option = menuRef.current?.querySelector<HTMLElement>(
      `[data-index="${activeIndex}"]`,
    );
    option?.scrollIntoView?.({ block: "nearest" });
  }, [isOpen, activeIndex]);

  const handleKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (disabled) return;
    if (!isOpen) {
      if (event.key === "ArrowDown" || event.key === "ArrowUp" || event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openMenu();
      }
      return;
    }
    switch (event.key) {
      case "ArrowDown":
        event.preventDefault();
        setActiveIndex((index) => findEnabled(index, 1));
        break;
      case "ArrowUp":
        event.preventDefault();
        setActiveIndex((index) => findEnabled(index, -1));
        break;
      case "Home":
        event.preventDefault();
        setActiveIndex(findEnabled(-1, 1));
        break;
      case "End":
        event.preventDefault();
        setActiveIndex(findEnabled(0, -1));
        break;
      case "Enter":
      case " ":
        event.preventDefault();
        commit(activeIndex);
        break;
      case "Escape":
        event.preventDefault();
        event.stopPropagation();
        closeMenu();
        break;
      case "Tab":
        closeMenu();
        break;
      default: {
        if (event.key.length !== 1 || event.ctrlKey || event.metaKey || event.altKey) break;
        const now = Date.now();
        const next =
          now - typeahead.current.at < 600 ? typeahead.current.text + event.key : event.key;
        typeahead.current = { text: next, at: now };
        const needle = next.toLowerCase();
        const start = activeIndex >= 0 ? activeIndex : selectedIndex;
        for (let step = 1; step <= options.length; step++) {
          const index = (((start + step) % options.length) + options.length) % options.length;
          const option = options[index];
          if (!option.disabled && option.label.toLowerCase().startsWith(needle)) {
            setActiveIndex(index);
            break;
          }
        }
        break;
      }
    }
  };

  const portalTarget =
    isOpen && typeof document !== "undefined"
      ? (triggerRef.current?.closest("dialog") ?? document.body)
      : null;

  return (
    <>
      <button
        ref={triggerRef}
        id={id}
        type="button"
        className={["select", "select-trigger", className].filter(Boolean).join(" ")}
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={isOpen}
        aria-controls={isOpen ? listId : undefined}
        aria-activedescendant={
          isOpen && activeIndex >= 0 ? `${listId}-opt-${activeIndex}` : undefined
        }
        aria-label={ariaLabel}
        aria-labelledby={ariaLabelledBy}
        aria-describedby={ariaDescribedBy}
        aria-invalid={ariaInvalid || undefined}
        disabled={disabled}
        onClick={() => (isOpen ? closeMenu() : openMenu())}
        onKeyDown={handleKeyDown}
      >
        <span dir="auto" className="select-trigger__value">{selected?.label ?? placeholder}</span>
        <ChevronDown size={16} aria-hidden className="select-trigger__chevron" />
      </button>

      {portalTarget &&
        createPortal(
          <ul
            ref={menuRef}
            id={listId}
            role="listbox"
            aria-label={ariaLabel}
            aria-labelledby={ariaLabelledBy}
            className="select-menu"
            style={
              menuStyle ?? {
                left: 0,
                top: 0,
                visibility: "hidden",
              }
            }
          >
            {options.length === 0 && <li className="select-menu__empty">No options</li>}
            {options.map((option, index) => {
              const isSelected = option.value === value;
              return (
                <li
                  key={option.value}
                  id={`${listId}-opt-${index}`}
                  data-index={index}
                  role="option"
                  aria-selected={isSelected}
                  aria-disabled={option.disabled || undefined}
                  data-active={index === activeIndex || undefined}
                  className="select-menu__option"
                  onMouseDown={(event) => event.preventDefault()}
                  onMouseEnter={() => !option.disabled && setActiveIndex(index)}
                  onClick={() => commit(index)}
                >
                  <span dir="auto" className="select-menu__label">{option.label}</span>
                  {isSelected && <Check size={14} aria-hidden className="select-menu__check" />}
                </li>
              );
            })}
          </ul>,
          portalTarget,
        )}
    </>
  );
}
