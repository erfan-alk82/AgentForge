import { useState } from "react";
import { Trash2, UserPlus } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Project, ProjectRole } from "../api/types";
import { useResource } from "../hooks/useResource";
import { LoadError } from "./States";

const ROLES: ProjectRole[] = ["viewer", "member", "owner"];

/** The browser sends this cookie with every request, event streams included. */
function switchProject(id: string) {
  document.cookie = `agentforge_project=${encodeURIComponent(id)}; path=/; SameSite=Strict; max-age=31536000`;
  window.location.reload();
}

/** Which project you work in, and who else is in it. Only shown in users mode. */
export function ProjectsPanel() {
  const me = useResource(api.me);
  if (me.data?.mode !== "users") return null;
  return <Projects isAdmin={me.data.is_admin} />;
}

function Projects({ isAdmin }: { isAdmin: boolean }) {
  const projects = useResource(api.projects);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const current = projects.data?.find((project) => project.current);

  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    try {
      const created = await api.createProject(name);
      switchProject(created.id);
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <section className="split" aria-labelledby="projects-title">
      <div className="split__intro">
        <h2 className="panel__title" id="projects-title">
          Projects
        </h2>
        <p className="field__hint">
          Tasks, chats, workflows and workspaces belong to the project you are in.
        </p>
      </div>
      <div className="split__body panel stack">
        {projects.error && !projects.data && (
          <LoadError message={projects.error} onRetry={projects.reload} />
        )}
        {projects.data?.length === 0 && (
          <p className="field__hint">
            You are not in a project yet. Ask a project owner to add you.
          </p>
        )}
        {projects.data && projects.data.length > 0 && (
          <label className="field">
            <span className="field__label">Current project</span>
            <select
              className="input"
              value={current?.id ?? ""}
              onChange={(event) => switchProject(event.target.value)}
            >
              {projects.data.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name} ({project.role})
                </option>
              ))}
            </select>
          </label>
        )}
        {current?.role === "owner" && (
          <label className="field__hint">
            <input
              type="checkbox"
              checked={Boolean(current.share_transcripts)}
              onChange={(event) =>
                void api
                  .setShareTranscripts(current.id, event.target.checked)
                  .then(projects.reload)
                  .catch((err: unknown) => setError(errorMessage(err)))
              }
            />{" "}
            Members can read each other’s chats and task transcripts
          </label>
        )}
        {current && <Members key={current.id} project={current} />}
        {isAdmin && (
          <form className="form-actions" onSubmit={(event) => void create(event)}>
            <input
              className="input"
              aria-label="New project name"
              placeholder="New project name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              required
            />
            <button type="submit" className="btn">
              Create project
            </button>
          </form>
        )}
        {error && (
          <p className="field__error" role="alert">
            {error}
          </p>
        )}
      </div>
    </section>
  );
}

function Members({ project }: { project: Project }) {
  const members = useResource(() => api.members(project.id));
  const [name, setName] = useState("");
  const [role, setRole] = useState<ProjectRole>("member");
  const [error, setError] = useState<string | null>(null);
  const isOwner = project.role === "owner";

  const change = async (action: () => Promise<unknown>) => {
    setError(null);
    try {
      await action();
      await members.reload();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <div className="stack">
      <h3 className="field__label">Members</h3>
      {members.error && !members.data && (
        <LoadError message={members.error} onRetry={members.reload} />
      )}
      {members.data?.length === 0 && <p className="field__hint">No members yet.</p>}
      <ul className="stack">
        {members.data?.map((member) => (
          <li key={member.user_id} className="form-actions">
            <span>
              {member.name}, {member.role}
            </span>
            {isOwner && (
              <button
                type="button"
                className="btn"
                aria-label={`Remove ${member.name}`}
                onClick={() => void change(() => api.removeMember(project.id, member.user_id))}
              >
                <Trash2 size={14} aria-hidden />
              </button>
            )}
          </li>
        ))}
      </ul>
      {isOwner && (
        <form
          className="form-actions"
          onSubmit={(event) => {
            event.preventDefault();
            void change(async () => {
              await api.setMember(project.id, name, role);
              setName("");
            });
          }}
        >
          <input
            className="input"
            aria-label="User name"
            placeholder="User name"
            value={name}
            onChange={(event) => setName(event.target.value)}
            required
          />
          <select
            className="input"
            aria-label="Role"
            value={role}
            onChange={(event) => setRole(event.target.value as ProjectRole)}
          >
            {ROLES.map((option) => (
              <option key={option}>{option}</option>
            ))}
          </select>
          <button type="submit" className="btn">
            <UserPlus size={14} aria-hidden /> Add or change
          </button>
        </form>
      )}
      {error && (
        <p className="field__error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
