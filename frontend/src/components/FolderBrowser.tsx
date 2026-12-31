import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";
import { ArrowUp, Folder, FolderPlus, Loader2, X } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { DirectoryListing } from "../api/types";

type Props = {
  isOpen: boolean;
  onClose: () => void;
  /** Called with the chosen folder; `create` asks the server to make it first. */
  onPick: (path: string, suggestedName: string, create: boolean) => Promise<void>;
};

const FOLDER_NAME = /^[^\\/:*?"<>|]{1,80}$/;

function baseName(path: string): string {
  return path.split(/[\\/]/).filter(Boolean).pop() ?? path;
}

function joinPath(parent: string, name: string): string {
  const separator = parent.includes("\\") ? "\\" : "/";
  return parent.endsWith(separator) ? parent + name : parent + separator + name;
}

/** Modal folder picker. Only folders are listed; the server enforces the allowed roots. */
export function FolderBrowser({ isOpen, onClose, onPick }: Props) {
  const id = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [listing, setListing] = useState<DirectoryListing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setLoading] = useState(false);
  const [isSaving, setSaving] = useState(false);
  const [newName, setNewName] = useState("");

  const load = useCallback(async (path?: string) => {
    setLoading(true);
    setError(null);
    try {
      setListing(await api.browseFolders(path));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (isOpen && !dialog.open) {
      // showModal gives focus containment, Escape-to-close and an inert backdrop.
      if (typeof dialog.showModal === "function") dialog.showModal();
      else dialog.setAttribute("open", "");
      void load();
    } else if (!isOpen && dialog.open) {
      if (typeof dialog.close === "function") dialog.close();
      else dialog.removeAttribute("open");
    }
  }, [isOpen, load]);

  const pick = async (path: string, create: boolean) => {
    setSaving(true);
    setError(null);
    try {
      await onPick(path, baseName(path), create);
      setNewName("");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const native = "agentForgeNative" in window;
  useEffect(() => {
    if (!native || !isOpen || isSaving) return;
    const selected = (event: Event) => {
      const path = (event as CustomEvent<unknown>).detail;
      if (typeof path === "string" && path) void pick(path, false);
    };
    window.addEventListener("desktop-folder", selected);
    return () => window.removeEventListener("desktop-folder", selected);
  });

  const createFolder = (event: FormEvent) => {
    event.preventDefault();
    // React events bubble through portals: keep this submit away from enclosing forms.
    event.stopPropagation();
    const name = newName.trim();
    if (!listing || !FOLDER_NAME.test(name)) {
      setError('Use a folder name without \\ / : * ? " < > |');
      return;
    }
    void pick(joinPath(listing.path, name), true);
  };

  // Portal to <body>: the picker is used inside other forms, and forms must not nest.
  return createPortal(
    <dialog
      ref={dialogRef}
      className="dialog"
      aria-labelledby={`${id}-title`}
      onClose={onClose}
      onCancel={onClose}
    >
      <header className="dialog__head">
        <h2 className="dialog__title" id={`${id}-title`}>
          Choose a workspace folder
        </h2>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
          <X size={18} aria-hidden />
        </button>
      </header>

      <div className="browser__path">
        <button
          type="button"
          className="icon-btn"
          onClick={() => listing?.parent && void load(listing.parent)}
          disabled={!listing?.parent || isLoading}
          aria-label="Up one folder"
        >
          <ArrowUp size={16} aria-hidden />
        </button>
        <span className="mono browser__current" title={listing?.path}>
          {listing?.path ?? "…"}
        </span>
      </div>

      {error && (
        <p dir="auto" className="field__error" role="alert">
          {error}
        </p>
      )}

      <ul className="browser__list" aria-label="Folders" aria-busy={isLoading}>
        {isLoading && !listing && (
          <li className="browser__empty">
            <Loader2 size={16} className="spin" aria-hidden /> Loading…
          </li>
        )}
        {listing?.directories.length === 0 && (
          <li className="browser__empty">No folders here. Create one below or use this folder.</li>
        )}
        {listing?.directories.map((dir) => (
          <li key={dir.path}>
            <button type="button" className="browser__item" onClick={() => void load(dir.path)}>
              <Folder size={16} aria-hidden /> {dir.name}
            </button>
          </li>
        ))}
        {listing?.truncated && <li className="browser__empty">Showing the first 500 folders.</li>}
      </ul>

      <form className="browser__new" onSubmit={createFolder}>
        <label className="visually-hidden" htmlFor={`${id}-new`}>
          New folder name
        </label>
        <input
          id={`${id}-new`}
          className="input"
          value={newName}
          onChange={(e) => setNewName(e.target.value)}
          placeholder="New folder name"
          maxLength={80}
        />
        <button type="submit" className="btn" disabled={!listing || isSaving}>
          <FolderPlus size={16} aria-hidden /> Create &amp; use
        </button>
      </form>

      <footer className="dialog__foot">
        {native && (
          <button type="button" className="btn" disabled={isSaving}
            onClick={() => window.location.assign("/desktop/pick")}>
            Browse on computer
          </button>
        )}
        <button type="button" className="btn btn--ghost" onClick={onClose}>
          Cancel
        </button>
        <button
          type="button"
          className="btn btn--primary"
          disabled={!listing || isSaving}
          onClick={() => listing && void pick(listing.path, false)}
        >
          {isSaving ? "Saving…" : "Use this folder"}
        </button>
      </footer>
    </dialog>,
    document.body,
  );
}
