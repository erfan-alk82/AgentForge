---
paths:
  - "frontend/src/**/*.tsx"
  - "frontend/src/**/*.css"
---

# Frontend Rules

These name the shared parts to use. The quality standard itself is in `CLAUDE.md`.

- Loading is never silent and never wrong: no blank area, and no empty state or "0" before the
  first answer. Use `LoadingState`; a failed load ends in `LoadError` with **Try again**
  (`components/States.tsx`).
- When you change the layout of a screen, change its loading placeholder too, so nothing jumps.
- Ask with `confirmAction()` (`lib/confirm.ts`) before a step that cannot be undone, and name the
  action on the button. A step that can be undone does not ask.
- Confirm success with `toast()`. Errors stay next to what failed.
- Controls side by side have one height. Use the shared controls in `components/ui/` and the
  tokens in `theme.css`, not hand-set sizes or colors.
- The person stays where they are: an event from a run never switches the page or moves focus.
- Add helper text only when someone needs it to decide or act.
- When you change a term, search the whole interface and the docs for it and change them all.
