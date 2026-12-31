import { useState } from "react";
import { api, errorMessage } from "../api/client";
import type { Project } from "../api/types";
import { useResource } from "../hooks/useResource";
import { DeploymentPanel } from "./DeploymentPanel";
import { PullRequestSettings } from "./PullRequestSettings";
import { SaveRow, type SaveStatus } from "./ui/SaveRow";

/** The current project's checks and pull request settings. Shown to its owner. */
export function ProjectChecksPanel() {
  const projects = useResource(api.projects);
  const current = Array.isArray(projects.data)
    ? projects.data.find((project) => project.current)
    : undefined;
  if (current?.role !== "owner") return null;
  return (
    <>
      <ProjectChecksForm key={current.id} project={current} onSaved={projects.reload} />
      <PullRequestSettings
        key={`pulls-${current.id}`}
        project={current}
        onSaved={projects.reload}
      />
      <DeploymentPanel key={`deploy-${current.id}`} project={current} />
    </>
  );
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
  const [status, setStatus] = useState<SaveStatus>("idle");
  const [error, setError] = useState<string | null>(null);

  const isDirty = test !== (project.test_command ?? "") || lint !== (project.lint_command ?? "");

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
        <h3 className="panel__title" id="checks-title">
          Checks
        </h3>
        <p className="field__hint">
          A task that changes {project.name} is done only when these pass. They run in the task’s
          folder, not in a sandbox, and follow its command approval setting.
        </p>
      </div>
      <form className="split__body panel stack" onSubmit={(event) => void save(event)}>
        <label className="field">
          <span className="field__label">Test command</span>
          <input dir="auto"
            className="input mono"
            value={test}
            maxLength={1000}
            spellCheck={false}
            autoCapitalize="off"
            placeholder="e.g. pytest -q"
            onChange={(event) => {
              setTest(event.target.value);
              setStatus("idle");
            }}
          />
        </label>
        <label className="field">
          <span className="field__label">Lint command</span>
          <input dir="auto"
            className="input mono"
            value={lint}
            maxLength={1000}
            spellCheck={false}
            autoCapitalize="off"
            placeholder="e.g. ruff check ."
            onChange={(event) => {
              setLint(event.target.value);
              setStatus("idle");
            }}
          />
        </label>
        {error && (
          <p className="field__error" role="alert">
            {error}
          </p>
        )}
        <SaveRow status={status} isDirty={isDirty} label="Save checks" />
      </form>
    </section>
  );
}
