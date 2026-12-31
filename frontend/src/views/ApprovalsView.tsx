import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Check, ExternalLink, ShieldAlert, ShieldCheck, X, XCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import { LoadError, LoadingState, StaleNotice } from "../components/States";
import { confirmAction } from "../lib/confirm";
import type { BatchResult, InboxItem } from "../api/types";
import { DiffView } from "../components/DiffView";
import { MemoryWarnings } from "../components/MemoryWarnings";
import { PausedTasks } from "../components/PausedTasks";
import { SpecSignOffs } from "../components/SpecSignOffs";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { useProjectEvents } from "../hooks/useProjectEvents";
import { useResource } from "../hooks/useResource";
import { batchSummary, describeRequest, liveSelection, moveIndex } from "../lib/approvals";
import { firstLine, relativeTime } from "../lib/format";
import { ROLE_LABEL, type AgentRole } from "../lib/plan";

const POLL_MS = 3000;
const OPEN_DETAILS_UP_TO = 3;
const CONTENT_PREVIEW_CHARS = 4000;

type Decision = "approve" | "reject";

/** Last folder of a path ("D:/code/app" → "app"); the full path is in the tooltip. */
export function folderName(path: string): string {
  const parts = path.split(/[\\/]/).filter(Boolean);
  return parts.at(-1) ?? path;
}

/** Results of a batch as one line: "Approved 2 actions. 1 could not be decided …". */
export function summarizeResults(decision: Decision, results: readonly BatchResult[]): string {
  const done = results.filter((r) => r.ok).length;
  const failed = results.length - done;
  const verb = decision === "approve" ? "Approved" : "Rejected";
  const head = `${verb} ${done} ${done === 1 ? "action" : "actions"}.`;
  if (failed === 0) return head;
  return `${head} ${failed} could not be decided (already decided or the task ended).`;
}

/**
 * Every pending approval across tasks.
 *
 * Safety: like the approval gate, nothing here takes focus by itself and the
 * shortcuts only work on a row the user has focused. Batch actions apply only to
 * rows the user ticked, and approving a batch asks for confirmation first.
 */
export function ApprovalsView() {
  const inbox = useResource(api.approvalInbox, POLL_MS);
  useProjectEvents(["approval."], inbox.reload);
  const items = inbox.data ?? [];
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const [focus, setFocus] = useState(0);
  const [busy, setBusy] = useState<ReadonlySet<string>>(new Set());
  const [pending, setPending] = useState<Decision>("approve");
  const titleRef = useRef<HTMLHeadingElement>(null);
  const [note, setNote] = useState("");
  const [message, setMessage] = useState<{ text: string; isError: boolean } | null>(null);
  const rowRefs = useRef<(HTMLLIElement | null)[]>([]);
  const focusAfterDecision = useRef(false);

  const chosen = liveSelection(selected, items);
  const chosenItems = items.filter((item) => chosen.includes(item.id));
  const focusIndex = Math.min(focus, Math.max(items.length - 1, 0));
  const isBusy = busy.size > 0;

  // Keep the keyboard user's place after a decided row disappears.
  useEffect(() => {
    if (!focusAfterDecision.current) return;
    focusAfterDecision.current = false;
    // With the queue empty there is no row left to go to.
    (items.length > 0 ? rowRefs.current[focusIndex] : titleRef.current)?.focus();
  }, [items.length, focusIndex]);

  const decide = async (ids: string[], decision: Decision) => {
    if (ids.length === 0) return;
    setBusy(new Set(ids));
    setPending(decision);
    setMessage(null);
    try {
      const results = await api.decideApprovals(ids, decision, note);
      setMessage({ text: summarizeResults(decision, results), isError: results.some((r) => !r.ok) });
      setSelected((current) => new Set([...current].filter((id) => !ids.includes(id))));
      if (ids.length > 1) setNote("");
      await inbox.reload();
    } catch (err) {
      setMessage({ text: errorMessage(err), isError: true });
    } finally {
      setBusy(new Set());
    }
  };

  const decideOne = (item: InboxItem, decision: Decision) => {
    focusAfterDecision.current = true;
    void decide([item.id], decision);
  };

  const decideChosen = async (decision: Decision) => {
    // A decision cannot be taken back, so several at once are listed first.
    if (decision === "approve" || chosenItems.length > 1) {
      const confirmed = await confirmAction(
        decision === "approve"
          ? { message: batchSummary("Approve", chosenItems), confirmLabel: "Approve selected" }
          : {
              message: batchSummary("Reject", chosenItems),
              confirmLabel: "Reject selected",
              tone: "danger",
            },
      );
      if (!confirmed) return;
    }
    void decide(chosen, decision);
  };

  const toggle = (id: string) =>
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const moveFocus = (delta: number) => {
    const next = moveIndex(focusIndex, delta, items.length);
    setFocus(next);
    rowRefs.current[next]?.focus();
  };

  const handleRowKey = (event: KeyboardEvent<HTMLLIElement>, item: InboxItem, index: number) => {
    // Only on the row itself: never steal keys from its buttons, checkbox or links.
    if (event.target !== event.currentTarget) return;
    if (event.ctrlKey || event.metaKey || event.altKey || isBusy) return;
    const actions: Record<string, () => void> = {
      j: () => moveFocus(1),
      ArrowDown: () => moveFocus(1),
      k: () => moveFocus(-1),
      ArrowUp: () => moveFocus(-1),
      x: () => toggle(item.id),
      " ": () => toggle(item.id),
      a: () => decideOne(item, "approve"),
      r: () => decideOne(item, "reject"),
      o: () => navigate(routeHref.run(item.run_id)),
      Enter: () => navigate(routeHref.run(item.run_id)),
    };
    const action = actions[event.key];
    if (!action) return;
    event.preventDefault();
    setFocus(index);
    action();
  };

  const allChosen = items.length > 0 && chosen.length === items.length;
  const selectLabel = chosen.length > 0 ? `${chosen.length} selected` : `Select all (${items.length})`;

  return (
    <div className="page inbox">
      <header className="page__header">
        <div>
          <h1 className="page__title" ref={titleRef} tabIndex={-1}>
            Approvals
          </h1>
          <p className="page__lede">
            What your agents need from you. Nothing here runs until you decide.
          </p>
        </div>
      </header>
      <SpecSignOffs />
      <PausedTasks />

      {inbox.error && !inbox.data && (
        <LoadError message={`Couldn’t load approvals. ${inbox.error}`} onRetry={inbox.reload} />
      )}
      {inbox.loading && !inbox.data && <LoadingState label="Loading approvals…" />}
      {inbox.error && inbox.data && <StaleNotice onRetry={inbox.reload} />}

      <div aria-live="polite">
        {message && (
          <div className={`notice ${message.isError ? "notice--error" : "notice--ok"}`}>
            {message.isError ? <XCircle size={16} aria-hidden /> : <ShieldCheck size={16} aria-hidden />}{" "}
            {message.text}
          </div>
        )}
      </div>

      {inbox.data && items.length === 0 && (
        <div className="empty">
          <h2 className="empty__title">Nothing to approve</h2>
          <p>
            When an agent wants to change a file or run a command, it waits here and in its task
            until you approve or reject it.
          </p>
        </div>
      )}

      {items.length > 0 && (
        <>
          <div className="inbox__bar" role="toolbar" aria-label="Selected approvals">
            <label className="inbox__all">
              <input
                type="checkbox"
                checked={allChosen}
                ref={(el) => {
                  if (el) el.indeterminate = chosen.length > 0 && !allChosen;
                }}
                onChange={() => setSelected(allChosen ? new Set() : new Set(items.map((i) => i.id)))}
              />
              {selectLabel}
            </label>
            <label className="visually-hidden" htmlFor="inbox-note">
              Note for the agents (optional)
            </label>
            <input dir="auto"
              id="inbox-note"
              className="input inbox__note"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Optional note for the agents"
              maxLength={2000}
            />
            <button
              type="button"
              className="btn btn--approve"
              disabled={chosen.length === 0 || isBusy}
              onClick={() => void decideChosen("approve")}
            >
              <Check size={16} aria-hidden /> Approve selected
            </button>
            <button
              type="button"
              className="btn btn--danger"
              disabled={chosen.length === 0 || isBusy}
              onClick={() => void decideChosen("reject")}
            >
              <X size={16} aria-hidden /> Reject selected
            </button>
          </div>
          <p className="inbox__keys" id="inbox-keys">
            Focus a request, then <kbd>J</kbd> <kbd>K</kbd> move · <kbd>A</kbd> approve · <kbd>R</kbd> reject ·{" "}
            <kbd>X</kbd> select · <kbd>O</kbd> open task
          </p>
          <ul className="inbox__list" aria-label="Pending approvals" aria-describedby="inbox-keys">
            {items.map((item, index) => (
              <InboxRow
                key={item.id}
                item={item}
                rowRef={(el) => {
                  rowRefs.current[index] = el;
                }}
                isFocusTarget={index === focusIndex}
                isSelected={selected.has(item.id)}
                pending={busy.has(item.id) ? pending : null}
                isDisabled={isBusy}
                isOpen={items.length <= OPEN_DETAILS_UP_TO}
                onFocus={() => setFocus(index)}
                onKeyDown={(event) => handleRowKey(event, item, index)}
                onToggle={() => toggle(item.id)}
                onDecide={(decision) => decideOne(item, decision)}
              />
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

type RowProps = {
  item: InboxItem;
  rowRef: (el: HTMLLIElement | null) => void;
  isFocusTarget: boolean;
  isSelected: boolean;
  /** The decision on its way for this row. */
  pending: Decision | null;
  isDisabled: boolean;
  isOpen: boolean;
  onFocus: () => void;
  onKeyDown: (event: KeyboardEvent<HTMLLIElement>) => void;
  onToggle: () => void;
  onDecide: (decision: Decision) => void;
};

function InboxRow(props: RowProps) {
  const { item, rowRef, isFocusTarget, isSelected, pending, isDisabled, isOpen } = props;
  const { verb, target } = describeRequest(item);
  const titleId = `inbox-${item.id}-title`;
  const role = item.agent ? (ROLE_LABEL[item.agent as AgentRole] ?? item.agent) : null;
  // Parallel branches can share a role; the agent's own name tells them apart.
  const agent = item.agent_name || role;

  return (
    <li
      ref={rowRef}
      className="inbox__item"
      data-selected={isSelected}
      tabIndex={isFocusTarget ? 0 : -1}
      aria-labelledby={titleId}
      aria-busy={pending !== null}
      onFocus={(event) => event.target === event.currentTarget && props.onFocus()}
      onKeyDown={props.onKeyDown}
    >
      <input
        type="checkbox"
        className="inbox__check"
        checked={isSelected}
        onChange={props.onToggle}
        aria-label={`Select: ${verb} ${target}`}
      />
      <div className="inbox__main">
        <p className="inbox__title" id={titleId}>
          <ShieldAlert size={16} aria-hidden className="inbox__icon" />
          <span>{verb}</span>
          {target && <code className="inbox__target">{target}</code>}
        </p>
        <p className="inbox__meta">
          {agent && (
            <span className="agent-badge" data-agent={item.agent ?? undefined}>
              {agent}
            </span>
          )}
          <a href={routeHref.run(item.run_id)} className="inbox__task">
            {firstLine(item.run_task)} <ExternalLink size={12} aria-hidden />
          </a>
          <span className="mono" title={item.workspace}>
            {folderName(item.workspace)}
          </span>
          <time dateTime={item.created_at}>{relativeTime(item.created_at)}</time>
        </p>
        {item.approval_reason && <p className="field__hint">{item.approval_reason}</p>}
        <MemoryWarnings warnings={item.warnings ?? []} />
        <RequestDetail item={item} isOpen={isOpen} />
      </div>
      <div className="inbox__actions">
        <button
          type="button"
          className="btn btn--approve"
          disabled={isDisabled}
          onClick={() => props.onDecide("approve")}
        >
          <Check size={16} aria-hidden /> {pending === "approve" ? "Approving…" : "Approve"}
        </button>
        <button
          type="button"
          className="btn btn--danger"
          disabled={isDisabled}
          onClick={() => props.onDecide("reject")}
        >
          <X size={16} aria-hidden /> {pending === "reject" ? "Rejecting…" : "Reject"}
        </button>
      </div>
    </li>
  );
}

function RequestDetail({ item, isOpen }: { item: InboxItem; isOpen: boolean }) {
  if (item.tool === "run_command") {
    return <pre className="code-block">{`$ ${String(item.arguments.command ?? "")}`}</pre>;
  }
  if (item.preview) {
    return (
      <details className="output" open={isOpen}>
        <summary>Changes</summary>
        <DiffView diff={item.preview} />
      </details>
    );
  }
  if (item.tool === "write_file") {
    const content = String(item.arguments.content ?? "");
    const isLong = content.length > CONTENT_PREVIEW_CHARS;
    const shown = isLong ? `${content.slice(0, CONTENT_PREVIEW_CHARS)}\n…` : content;
    return (
      <details className="output" open={isOpen}>
        <summary>New file ({content.length} characters)</summary>
        <pre className="code-block">{shown}</pre>
      </details>
    );
  }
  return (
    <details className="output" open={isOpen}>
      <summary>Arguments</summary>
      <pre className="code-block">{JSON.stringify(item.arguments, null, 2)}</pre>
    </details>
  );
}
