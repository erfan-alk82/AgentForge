import { useEffect, useRef, useState } from "react";
import { ArrowLeft, FileText, FlaskConical, Pencil } from "lucide-react";
import { api, errorMessage } from "../../api/client";
import type { ProjectTask, Spec } from "../../api/types";
import { navigate, routeHref } from "../../hooks/useHashRoute";
import { forget, readKept } from "../../lib/persist";
import { openRound, specStatus } from "../../lib/specs";
import { toast } from "../../lib/toast";
import { BuildStep } from "./BuildStep";
import { PrototypeFeedback } from "./PrototypeFeedback";
import { Questions } from "./Questions";
import { SignOff } from "./SignOff";
import { SpecEditor } from "./SpecEditor";
import { SpecRecord } from "./SpecRecord";
import { SpecSteps } from "./SpecSteps";
import { SpecText } from "./SpecText";

/** What the person can do next, in words. */
function nextStep(spec: Spec, tasks: ProjectTask[]): string {
  const count = openRound(spec)?.questions.length ?? 0;
  if (spec.status === "clarifying") return `${count} ${count === 1 ? "question" : "questions"} for you`;
  if (spec.status === "ready") return "Nothing is unclear any more";
  if (spec.status === "prototyping") return "React to the prototype";
  if (spec.status === "drafted") return "Read the spec, then decide";
  const done = tasks.filter((task) => task.status === "done").length;
  if (tasks.length > 0 && done === tasks.length) return "Every planned task is done";
  if (tasks.some((task) => task.status !== "todo")) return `${done} of ${tasks.length} tasks done`;
  return "Ready to build";
}

/** One spec: how far it is, the next step, and the text everybody agrees on. */
export function SpecDetail({
  spec,
  tasks,
  onChanged,
  onBack,
  onOpenBoard,
}: {
  spec: Spec;
  /** The tasks planned from this spec. */
  tasks: ProjectTask[];
  onChanged: () => unknown;
  onBack: () => void;
  onOpenBoard: () => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [working, setWorking] = useState<string | null>(null);
  const editKey = `specs.edit.${spec.id}.${spec.version ?? 0}`;
  const [isEditing, setEditing] = useState(() => readKept(editKey, spec.content) !== spec.content);
  const nextRef = useRef<HTMLHeadingElement>(null);
  const documentRef = useRef<HTMLHeadingElement>(null);
  const status = specStatus(spec.status);
  const busy = working !== null;
  const open = openRound(spec);
  const isWritten = Boolean(spec.path);

  // The control that was pressed is gone after a step, so the next one takes the focus.
  const at = `${spec.status} ${spec.rounds.length} ${spec.version ?? 0}`;
  const wasAt = useRef(at);
  useEffect(() => {
    if (wasAt.current === at) return;
    wasAt.current = at;
    if (document.activeElement === document.body) nextRef.current?.focus();
  }, [at]);

  /** Success needs no toast: the next step is shown and takes the focus. */
  const act = async (label: string, action: () => Promise<unknown>) => {
    const pressed = document.activeElement;
    setError(null);
    setWorking(label);
    try {
      await action();
      return true;
    } catch (err) {
      setError(errorMessage(err));
      return false;
    } finally {
      // Also after a refusal: a spec file that was changed elsewhere reopens the sign-off.
      await onChanged();
      setWorking(null);
      // A disabled button loses the focus; after a refusal it is there to be pressed again.
      window.requestAnimationFrame(() => {
        if (document.activeElement === document.body && pressed instanceof HTMLElement)
          pressed.focus();
      });
    }
  };

  const closeEditor = () => {
    setEditing(false);
    window.requestAnimationFrame(() => documentRef.current?.focus());
  };

  const save = async (text: string) => {
    const isSaved = await act("Saving a new version…", () => api.editSpec(spec.id, text));
    if (!isSaved) return;
    toast("New version saved");
    forget(editKey);
    closeEditor();
  };

  const isDeciding = spec.status === "drafted" && !isEditing;
  // Said next to the control that was pressed; the sign-off sits below the document.
  const progress = (
    <>
      {working && (
        <p className="working" role="status">
          {working}
        </p>
      )}
      {error && (
        <p dir="auto" className="field__error" role="alert">
          {error}
        </p>
      )}
    </>
  );

  return (
    <article className="panel spec" aria-labelledby="spec-title" aria-busy={busy}>
      <button type="button" className="btn btn--ghost spec__back" onClick={onBack}>
        <ArrowLeft size={16} aria-hidden /> All specs
      </button>
      <header className="spec__head">
        <h2 dir="auto" className="panel__title spec__title" id="spec-title" tabIndex={-1}>
          {spec.title}
        </h2>
        <span dir="auto" className="badge" data-status={status.tone}>
          {status.label}
        </span>
      </header>
      <SpecSteps current={status.step} />

      <section className="spec-next" aria-labelledby="spec-next-title">
        <h3 dir="auto" className="spec-next__title" id="spec-next-title" ref={nextRef} tabIndex={-1}>
          {nextStep(spec, tasks)}
        </h3>
        {open && (
          <Questions
            key={spec.rounds.length}
            round={open}
            keepAs={`specs.answers.${spec.id}.${spec.rounds.length}`}
            busy={busy}
            onAnswer={(answers) =>
              act("Reading your answers…", () => api.answerSpec(spec.id, answers))
            }
          />
        )}
        {spec.status === "ready" && (
          <>
            <p className="spec-next__text">
              Have the spec and its plan written now. Not sure what you want yet? Try a prototype
              first; it is thrown away after you react to it.
            </p>
            <div className="form-actions">
              <button
                className="btn btn--primary"
                type="button"
                disabled={busy}
                onClick={() =>
                  void act("Writing the spec and plan…", () => api.writeSpec(spec.id))
                }
              >
                <FileText size={16} aria-hidden /> Write the spec and plan
              </button>
              <button
                className="btn"
                type="button"
                disabled={busy}
                onClick={() =>
                  void act("Starting the prototype…", () => api.prototypeSpec(spec.id))
                }
              >
                <FlaskConical size={16} aria-hidden /> Build a throwaway prototype
              </button>
            </div>
          </>
        )}
        {spec.status === "prototyping" && spec.prototype_run_id && (
          <PrototypeFeedback
            runId={spec.prototype_run_id}
            keepAs={`specs.reaction.${spec.id}.${spec.feedback.length}`}
            busy={busy}
            onSend={(text) =>
              act("Saving your reaction…", () => api.prototypeFeedback(spec.id, text))
            }
          />
        )}
        {spec.status === "drafted" && (
          <p className="spec-next__text">
            Approving turns the plan into tasks. Nothing is built before that.
          </p>
        )}
        {spec.status === "approved" && (
          <BuildStep
            tasks={tasks}
            busy={busy}
            onStart={() =>
              act("Starting the work…", async () => {
                const run = await api.implementSpec(spec.id);
                navigate(routeHref.run(run.id));
              })
            }
            onOpenBoard={onOpenBoard}
          />
        )}
        {!isDeciding && progress}
      </section>

      {isWritten ? (
        <section className="spec__document" aria-labelledby="spec-text-title">
          <div className="spec__bar">
            <div>
              <h3 className="spec__label" id="spec-text-title" ref={documentRef} tabIndex={-1}>
                Spec and plan
              </h3>
              <p className="field__hint spec__meta">
                Version {spec.version}
                {spec.status === "approved" && spec.approved_by
                  ? `, approved by ${spec.approved_by}`
                  : ""}
                , in <code>{spec.path}</code>
              </p>
            </div>
            {!isEditing && (
              <button
                type="button"
                className="btn"
                disabled={busy}
                aria-label="Edit the spec"
                onClick={() => setEditing(true)}
              >
                <Pencil size={14} aria-hidden /> Edit
              </button>
            )}
          </div>
          {isEditing ? (
            <SpecEditor
              key={editKey}
              content={spec.content}
              keepAs={editKey}
              isApproved={spec.status === "approved"}
              busy={busy}
              onSave={(text) => void save(text)}
              onClose={closeEditor}
            />
          ) : (
            <SpecText source={spec.content} title={spec.title} />
          )}
        </section>
      ) : (
        <section className="spec__document" aria-label="So far">
          <SpecRecord spec={spec} />
        </section>
      )}

      {isDeciding && (
        <SignOff
          key={spec.version}
          progress={progress}
          keepAs={`specs.reason.${spec.id}.${spec.version ?? 0}`}
          busy={busy}
          onApprove={() => act("Approving…", () => api.approveSpec(spec.id))}
          onReject={(reason) =>
            act("Sending it back…", () => api.rejectSpec(spec.id, reason))
          }
        />
      )}
    </article>
  );
}
