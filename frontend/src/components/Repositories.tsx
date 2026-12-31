import { useId, useState } from "react";
import { ChevronRight, FolderGit2, Plus, SlidersHorizontal } from "lucide-react";
import { routeHref } from "../hooks/useHashRoute";
import type { Resource } from "../hooks/useResource";
import type { ConnectedRepo, Repositories as Stored } from "../api/types";
import { relativeTime } from "../lib/format";
import { folderName } from "../lib/paths";
import { missingRights, repoState } from "../lib/repositories";
import { toast } from "../lib/toast";
import { ConnectRepository } from "./integrations/ConnectRepository";
import { ProjectDefaults } from "./integrations/ProjectDefaults";
import { LoadError, LoadingState, StaleNotice } from "./States";

/** The repositories this project works with, and whether work in each can go through. */
export function Repositories({ stored }: { stored: Resource<Stored> }) {
  const id = useId();
  const [open, setOpen] = useState<"connect" | "defaults" | null>(null);
  const repos = stored.data?.repos ?? [];

  const done = async (message: string) => {
    setOpen(null);
    toast(message);
    await stored.reload();
  };

  return (
    <section className="panel stack" aria-labelledby={`${id}-title`}>
      <div className="integration__head">
        <FolderGit2 size={22} aria-hidden />
        <h2 className="panel__title integration__title" id={`${id}-title`}>
          Repositories
        </h2>
        {stored.data && (
          <div className="integration__actions">
            <button type="button" className="btn" onClick={() => setOpen("defaults")}>
              <SlidersHorizontal size={14} aria-hidden /> Project defaults
            </button>
            {repos.length > 0 && (
              <button
                type="button"
                className="btn btn--primary"
                onClick={() => setOpen("connect")}
              >
                <Plus size={14} aria-hidden /> Connect repository
              </button>
            )}
          </div>
        )}
      </div>

      {stored.loading && !stored.data && <LoadingState label="Loading repositories…" />}
      {stored.error &&
        (stored.data ? (
          <StaleNotice onRetry={stored.reload} />
        ) : (
          <LoadError message={stored.error} onRetry={stored.reload} />
        ))}
      {stored.data && repos.length === 0 && (
        <div className="empty">
          <h3 className="empty__title">No repository connected</h3>
          <p>
            Connect one to work on its issues, set rules for agents and finish tasks as pull
            requests. Until then agents go by each folder&rsquo;s Git remote.
          </p>
          <button type="button" className="btn btn--primary" onClick={() => setOpen("connect")}>
            <Plus size={16} aria-hidden /> Connect repository
          </button>
        </div>
      )}
      {repos.length > 0 && (
        <ul className="repo-list" aria-labelledby={`${id}-title`}>
          {repos.map((repo) => (
            <RepositoryRow key={repo.repo} repo={repo} />
          ))}
        </ul>
      )}

      {open === "connect" && (
        <ConnectRepository
          connected={repos.map((repo) => repo.repo)}
          onClose={() => setOpen(null)}
          onDone={done}
        />
      )}
      {open === "defaults" && stored.data && (
        <ProjectDefaults
          settings={stored.data.defaults}
          onClose={() => setOpen(null)}
          onDone={done}
        />
      )}
    </section>
  );
}

/** Why the badge says what it says, in one line. */
function detail(repo: ConnectedRepo): string | null {
  if (repo.health?.error) return repo.health.error;
  const missing = missingRights(repo);
  if (missing.length === 0) return null;
  return `The token lacks: ${missing.map((right) => right.label.toLowerCase()).join(", ")}.`;
}

function RepositoryRow({ repo }: { repo: ConnectedRepo }) {
  const state = repoState(repo);
  const why = detail(repo);
  const facts = [
    repo.rights && (repo.rights.private ? "Private" : "Public"),
    repo.workspace ? `Folder: ${folderName(repo.workspace)}` : "No folder linked",
    repo.health && `Checked ${relativeTime(repo.health.checked_at)}`,
  ].filter(Boolean);
  return (
    <li className="repo-row">
      <div className="repo-row__text">
        <a className="repo-row__name mono" href={routeHref.repository(repo.repo)}>
          {repo.repo}
        </a>
        <span className="repo-row__facts">{facts.join(" · ")}</span>
        {why && <span className="repo-row__why">{why}</span>}
      </div>
      <span dir="auto" className="badge" data-status={state.tone}>
        {state.label}
      </span>
      <ChevronRight size={18} className="repo-row__go" aria-hidden />
    </li>
  );
}
