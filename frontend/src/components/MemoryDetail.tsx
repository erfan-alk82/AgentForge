import { useEffect, useId, useRef, useState } from "react";
import { Check, Link2, RotateCcw, ShieldQuestion, Trash2, Users, X } from "lucide-react";
import { api, errorMessage } from "../api/client";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import type { MemoryDetail as Detail, MemoryItem, MemoryLinkKind, MemoryStatus } from "../api/types";
import { relativeTime } from "../lib/format";
import { KIND_LABEL, LINK_KINDS, LINK_LABEL, sourceLabel, STATUS_LABEL } from "../lib/memory";
import { Drawer } from "./Drawer";
import { draftProblems, MemoryForm, toInput, type MemoryDraft } from "./MemoryForm";
import { Select } from "./ui/Select";

type Props = {
  itemId: string | null;
  workspace: string;
  /** The workspace's items, to name and pick link targets. */
  items: readonly MemoryItem[];
  onClose: () => void;
  onChanged: () => Promise<void>;
};

const ACTION_LABEL: Record<string, string> = {
  created: "Created",
  proposed: "Proposed",
  edited: "Edited",
  confirmed: "Confirmed",
  purged: "Removed",
};

function toDraft(item: MemoryItem): MemoryDraft {
  const { kind, title, body, confidence } = item;
  return { kind, title, body, confidence, pathsText: item.paths.join("\n") };
}

/** Status changes offered for an item, with the most useful first. */
function statusActions(status: MemoryStatus): { to: MemoryStatus; label: string }[] {
  if (status === "proposed") return [{ to: "active", label: "Confirm" }];
  if (status === "active") return [{ to: "disputed", label: "Dispute" }];
  return [{ to: "active", label: "Make active again" }];
}

export function MemoryDetail({ itemId, workspace, items, onClose, onChanged }: Props) {
  const id = useId();
  const [detail, setDetail] = useState<Detail | null>(null);
  const [draft, setDraft] = useState<MemoryDraft | null>(null);
  const [triedSave, setTriedSave] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [linkTarget, setLinkTarget] = useState("");
  const [linkKind, setLinkKind] = useState<MemoryLinkKind>("relates_to");

  const shownId = useRef(itemId);

  const load = async (target: string) => {
    const next = await api.getMemory(target, workspace);
    if (shownId.current !== target) return; // another item was opened meanwhile
    setDetail(next);
    setDraft(toDraft(next.item));
  };

  useEffect(() => {
    shownId.current = itemId;
    setDetail(null);
    setDraft(null);
    setError(null);
    setTriedSave(false);
    if (!itemId) return;
    let isCurrent = true;
    api
      .getMemory(itemId, workspace)
      .then((next) => {
        if (!isCurrent) return;
        setDetail(next);
        setDraft(toDraft(next.item));
      })
      .catch((err) => isCurrent && setError(errorMessage(err)));
    return () => {
      isCurrent = false;
    };
  }, [itemId, workspace]);

  const act = async (action: () => Promise<unknown>, close = false) => {
    if (!itemId) return;
    setBusy(true);
    setError(null);
    try {
      await action();
      await onChanged();
      if (close) onClose();
      else await load(itemId);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const save = () => {
    if (!draft || !itemId) return;
    setTriedSave(true);
    if (Object.keys(draftProblems(draft)).length > 0) return;
    void act(() => api.updateMemory(itemId, toInput(draft)));
  };

  const remove = async () => {
    if (!detail) return;
    const confirmed = await confirmAction({
      message: `Delete “${detail.item.title}”? Agents stop seeing it; its history is kept.`,
      confirmLabel: "Delete memory",
      tone: "danger",
    });
    if (!confirmed) return;
    void act(async () => {
      await api.deleteMemory(detail.item.id);
      toast("Memory deleted");
    }, true);
  };

  const toggleShared = async () => {
    if (!detail) return;
    const { id: target, title, shared } = detail.item;
    if (!shared) {
      const confirmed = await confirmAction({
        message: `Share “${title}” with the project? Agents working on it for anyone in the project will see it.`,
        confirmLabel: "Share",
      });
      if (!confirmed) return;
    }
    void act(() => api.updateMemory(target, { shared: !shared }));
  };

  const item = detail?.item;
  const canShare = item && (item.shared || item.status === "active" || item.status === "disputed");
  const titleOf = (other: string) => items.find((i) => i.id === other)?.title ?? "An item not shown here";
  const linkable = items.filter((i) => i.id !== itemId && i.status !== "deleted");

  return (
    <Drawer
      isOpen={itemId !== null}
      title={item ? item.title : "Memory"}
      description={
        item
          ? `${KIND_LABEL[item.kind]} · ${STATUS_LABEL[item.status]} · from ${sourceLabel(item.source)}`
          : undefined
      }
      onClose={onClose}
      onSubmit={save}
      size="lg"
      footer={
        item && (
          <>
            <button
              type="button"
              className="btn btn--ghost btn--danger drawer__foot-start"
              disabled={busy}
              onClick={remove}
            >
              <Trash2 size={14} aria-hidden /> Delete
            </button>
            {statusActions(item.status).map(({ to, label }) => (
              <button
                key={to}
                type="button"
                className={to === "active" && item.status === "proposed" ? "btn btn--approve" : "btn"}
                disabled={busy}
                onClick={() => void act(() => api.updateMemory(item.id, { status: to }))}
              >
                {to === "active" && item.status === "proposed" && <Check size={14} aria-hidden />}
                {to === "disputed" && <ShieldQuestion size={14} aria-hidden />}
                {to === "active" && item.status !== "proposed" && <RotateCcw size={14} aria-hidden />}
                {label}
              </button>
            ))}
            {canShare && (
              <button type="button" className="btn" disabled={busy} onClick={() => void toggleShared()}>
                <Users size={14} aria-hidden /> {item.shared ? "Stop sharing" : "Share with project"}
              </button>
            )}
            <button type="submit" className="btn btn--primary" disabled={busy}>
              Save changes
            </button>
          </>
        )
      }
    >
      {error && (
        <p dir="auto" className="notice notice--error" role="alert">
          {error}
        </p>
      )}
      {!detail && !error && <p className="field__hint">Loading…</p>}
      {item?.status === "proposed" && (
        <p className="notice memory-notice">
          An agent proposed this. Agents won’t see it until you confirm it.
        </p>
      )}
      {item?.shared && (
        <p className="notice memory-notice">
          Shared with the project: agents see it in every folder of this project. Changes here
          change it for everyone.
        </p>
      )}
      {draft && <MemoryForm draft={draft} onChange={setDraft} showProblems={triedSave} />}

      {detail && (
        <section className="memory-section" aria-labelledby={`${id}-links`}>
          <h3 className="memory-section__title" id={`${id}-links`}>
            <Link2 size={14} aria-hidden /> Links
          </h3>
          {detail.links.length === 0 ? (
            <p className="field__hint">
              Not linked yet. Linked items are recalled together: asking about one brings up the
              other.
            </p>
          ) : (
            <ul className="memory-links">
              {detail.links.map((link) => {
                const isSource = link.src === item?.id;
                const other = isSource ? link.dst : link.src;
                return (
                  <li key={link.id}>
                    <span>
                      {isSource ? "This" : <strong dir="auto">{titleOf(other)}</strong>} {LINK_LABEL[link.kind]}{" "}
                      {isSource ? <strong dir="auto">{titleOf(other)}</strong> : "this"}
                    </span>
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label={`Remove link to ${titleOf(other)}`}
                      disabled={busy}
                      onClick={() => void act(() => api.unlinkMemory(link.id))}
                    >
                      <X size={14} aria-hidden />
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
          {linkable.length > 0 && item && (
            <div className="memory-link-form">
              <label className="visually-hidden" htmlFor={`${id}-link-kind`}>
                Link kind
              </label>
              <span className="field__hint">This</span>
              <Select
                id={`${id}-link-kind`}
                value={linkKind}
                options={LINK_KINDS.map((k) => ({ value: k.value, label: k.label }))}
                onChange={(next) => setLinkKind(next as MemoryLinkKind)}
              />
              <label className="visually-hidden" htmlFor={`${id}-link-target`}>
                Linked item
              </label>
              <Select
                id={`${id}-link-target`}
                value={linkTarget}
                options={[
                  { value: "", label: "Choose an item…" },
                  ...linkable.map((other) => ({ value: other.id, label: other.title })),
                ]}
                onChange={setLinkTarget}
              />
              <button
                type="button"
                className="btn"
                disabled={busy || !linkTarget}
                onClick={() =>
                  void act(async () => {
                    await api.linkMemory(workspace, item.id, linkTarget, linkKind);
                    setLinkTarget("");
                  })
                }
              >
                Link
              </button>
            </div>
          )}
        </section>
      )}

      {detail && (
        <section className="memory-section" aria-labelledby={`${id}-history`}>
          <h3 className="memory-section__title" id={`${id}-history`}>
            History
          </h3>
          <ol className="memory-history">
            {detail.history.map((change) => (
              <li key={change.id}>
                <span>
                  <strong dir="auto">{ACTION_LABEL[change.action] ?? change.action}</strong> by{" "}
                  {change.actor === "user" ? "you" : change.actor}
                  {describeChange(change.before, change.after)}
                </span>
                <time className="field__hint" dateTime={change.at}>
                  {relativeTime(change.at)}
                </time>
              </li>
            ))}
          </ol>
        </section>
      )}
    </Drawer>
  );
}

/** What an edit changed, in a few words ("title, status → disputed"). */
function describeChange(
  before: Record<string, unknown> | null,
  after: Record<string, unknown> | null,
): string {
  if (!before || !after) return "";
  const changed = Object.keys(after).filter(
    (key) => JSON.stringify(before[key]) !== JSON.stringify(after[key]),
  );
  if (changed.length === 0) return "";
  const parts = changed.map((key) =>
    key === "status" ? `status → ${STATUS_LABEL[after.status as MemoryStatus] ?? after.status}` : key,
  );
  return `: ${parts.join(", ")}`;
}
