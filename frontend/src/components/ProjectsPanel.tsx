import { useId, useState } from "react";
import { Trash2, UserPlus } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Project, ProjectRole } from "../api/types";
import { useResource } from "../hooks/useResource";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import { LoadError, LoadingState } from "./States";
import { Select } from "./ui/Select";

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
  const id = useId();
  const projects = useResource(api.projects);
  const [name, setName] = useState("");
  const [isCreating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const current = projects.data?.find((project) => project.current);

  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setCreating(true);
    try {
      const created = await api.createProject(name);
      switchProject(created.id);
    } catch (err) {
      setError(errorMessage(err));
      setCreating(false);
    }
  };

  return (
    <section className="split" aria-labelledby="projects-title">
      <div className="split__intro">
        <h3 className="panel__title" id="projects-title">
          Projects
        </h3>
        <p className="field__hint">
          Tasks, chats, workflows and workspaces belong to the project you are in.
        </p>
      </div>
      <div className="split__body panel stack">
        {projects.error && !projects.data && (
          <LoadError message={projects.error} onRetry={projects.reload} />
        )}
        {projects.loading && !projects.data && <LoadingState label="Loading projects…" rows={1} />}
        {projects.data?.length === 0 && (
          <p className="field__hint">
            You are not in a project yet. Ask a project owner to add you.
          </p>
        )}
        {projects.data && projects.data.length > 0 && (
          <div className="field">
            <label className="field__label" htmlFor={`${id}-current`}>
              Current project
            </label>
            <Select
              id={`${id}-current`}
              value={current?.id ?? ""}
              options={projects.data.map((project) => ({
                value: project.id,
                label: `${project.name} (${project.role})`,
              }))}
              onChange={switchProject}
              placeholder="Choose a project"
            />
          </div>
        )}
        {current?.role === "owner" && (
          <label className="check">
            <input
              type="checkbox"
              checked={Boolean(current.share_transcripts)}
              onChange={(event) =>
                void api
                  .setShareTranscripts(current.id, event.target.checked)
                  .then(projects.reload)
                  .catch((err: unknown) => setError(errorMessage(err)))
              }
            />
            <span className="check__label">
              Members can read each other’s chats and task transcripts
            </span>
          </label>
        )}
        {current && <Members key={current.id} project={current} />}
        {isAdmin && (
          <form className="specs-inline" onSubmit={(event) => void create(event)}>
            <input
              className="input"
              aria-label="New project name"
              placeholder="New project name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              required
            />
            <button type="submit" className="btn" disabled={isCreating}>
              {isCreating ? "Creating…" : "Create project"}
            </button>
          </form>
        )}
        {error && (
          <p dir="auto" className="field__error" role="alert">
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

  const change = async (action: () => Promise<unknown>, done: string) => {
    setError(null);
    try {
      await action();
      toast(done);
      await members.reload();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const remove = async (userId: string, userName: string) => {
    const confirmed = await confirmAction({
      message: `Remove ${userName} from ${project.name}? They lose access to its tasks, chats and workspaces.`,
      confirmLabel: "Remove member",
      tone: "danger",
    });
    if (confirmed) await change(() => api.removeMember(project.id, userId), "Member removed");
  };

  return (
    <div className="stack">
      <h4 className="field__label">Members</h4>
      {members.error && !members.data && (
        <LoadError message={members.error} onRetry={members.reload} />
      )}
      {members.loading && !members.data && <LoadingState label="Loading members…" rows={1} />}
      {members.data?.length === 0 && <p className="field__hint">No members yet.</p>}
      {members.data && members.data.length > 0 && (
        <ul className="member-list">
          {members.data.map((member) => (
            <li key={member.user_id} className="member-list__row">
              <span dir="auto" className="member-list__name">{member.name}</span>
              <span className="tag">{member.role}</span>
              {isOwner && (
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={`Remove ${member.name}`}
                  onClick={() => void remove(member.user_id, member.name)}
                >
                  <Trash2 size={16} aria-hidden />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {isOwner && (
        <form
          className="member-add"
          onSubmit={(event) => {
            event.preventDefault();
            void change(async () => {
              await api.setMember(project.id, name, role);
              setName("");
            }, "Member saved");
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
          <Select
            aria-label="Role"
            value={role}
            options={ROLES.map((option) => ({ value: option, label: option }))}
            onChange={(next) => setRole(next as ProjectRole)}
          />
          <button type="submit" className="btn">
            <UserPlus size={14} aria-hidden /> Add or change
          </button>
        </form>
      )}
      {error && (
        <p dir="auto" className="field__error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
