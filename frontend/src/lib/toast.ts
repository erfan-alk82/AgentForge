/** Short confirmations that an action worked ("Agent deleted"). Errors stay inline. */

export type Toast = { id: number; message: string };

type Listener = (toast: Toast) => void;

const listeners = new Set<Listener>();
let nextId = 1;

export function toast(message: string): void {
  const item = { id: nextId++, message };
  for (const listener of listeners) listener(item);
}

export function onToast(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
