import { useState } from "react";
import { api, errorMessage } from "../api/client";
import type { Project } from "../api/types";
import { useResource } from "../hooks/useResource";

/** The commands work has to pass in the current project. Shown to its owner. */
export function ProjectChecksPanel() {
  const projects = useResource(api.projects);
  const current = Array.isArray(projects.data)
    ? projects.data.find((project) => project.current)
    : undefined;
  if (current?.role !== "owner") return null;
  return <ProjectChecksForm key={current.id} project={current} onSaved={projects.reload} />;
}

function ProjectChecksForm({
  project,
  onSaved,
}: {
  project: Project;
  onSaved: () => unknown;
}) {
  const [test, setTest] = useState(project.test_command ?? "");
  const [lint, setLint] = useState(project.lint_command ?? "");
  const [status, setStatus] = useState<"idle" | "saving" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setStatus("saving");
    try {
      await api.setProjectChecks(project.id, { test_command: test, lint_command: lint });
      setStatus("saved");
      await onSaved();
    } catch (err) {
      setStatus("idle");
      setError(errorMessage(err));
    }
  };

  return (
    <section className="split" aria-labelledby="checks-title">
      <div className="split__intro">
        <h2 className="panel__title" id="checks-title">
          Checks
        </h2>
        <p className="field__hint">
          A task that changes {project.name} is done only when these pass. They run in the task’s
          folder, not in a sandbox, and follow its command approval setting.
        </p>
      </div>
      <form className="split__body panel stack" onSubmit={(event) => void save(event)}>
        <label className="field">
          <span className="field__label">Test command</span>
          <input
            className="input"
            value={test}
            maxLength={1000}
            onChange={(event) => setTest(event.target.value)}
          />
        </label>
        <label className="field">
          <span className="field__label">Lint command</span>
          <input
            className="input"
            value={lint}
            maxLength={1000}
            onChange={(event) => setLint(event.target.value)}
          />
        </label>
        {error && (
          <p className="field__error" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions">
          <button className="btn btn--primary" type="submit" disabled={status === "saving"}>
            {status === "saving" ? "Saving…" : "Save checks"}
          </button>
          <span role="status" className="field__hint">
            {status === "saved" ? "Saved." : ""}
          </span>
        </div>
      </form>
    </section>
  );
}
