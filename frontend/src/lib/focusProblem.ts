/** Puts the keyboard on the first field that is marked wrong, once its message is on screen. */
export function focusProblem(form: HTMLElement | null): void {
  window.requestAnimationFrame(() => {
    const field = form?.querySelector<HTMLElement>('[aria-invalid="true"]');
    field?.focus({ preventScroll: true });
    // In the middle, because a sticky bar may cover the edge the browser would scroll to.
    field?.scrollIntoView?.({ block: "center" });
  });
}
