import { useState } from "react";
import { ArrowLeft, ExternalLink, Unplug } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { ConnectedRepo } from "../api/types";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { useResource } from "../hooks/useResource";
import { confirmAction } from "../lib/confirm";
import { forget } from "../lib/persist";
import { repoState } from "../lib/repositories";
import { toast } from "../lib/toast";
import { RepoAccess } from "./integrations/RepoAccess";
import { RepoLabel } from "./integrations/RepoLabel";
import { RepoSettingsForm } from "./integrations/RepoSettingsForm";
import { ImportPlanning } from "./ImportPlanning";
import { ReviewPull } from "./ReviewPull";
import { LoadError, LoadingState, StaleNotice } from "./States";

/** One connected repository: what may be done with it, and its rules. */
export function RepositoryPage({ repo }: { repo: string }) {
  const stored = useResource(api.listRepositories);
  const github = useResource(api.githubStatus);
  const found = stored.data?.repos.find((r) => r.repo.toLowerCase() === repo.toLowerCase());
  const state = found && repoState(found);
  const host = github.data?.url;

  return (
    <div className="page page--integrations">
      <a className="btn btn--ghost repo-back" href={routeHref.integrations}>
        <ArrowLeft size={16} aria-hidden /> Integrations
      </a>
      <header className="page__header">
        <div>
          <h1 className="page__title repo-title">{found?.repo ?? repo}</h1>
          {found && state && (
            <p className="repo-title__facts">
              <span dir="auto" className="badge" data-status={state.tone}>
                {state.label}
              </span>
              {found.rights && (found.rights.private ? "Private" : "Public")}
            </p>
          )}
        </div>
        {found && host && (
          <a
            className="btn"
            href={`${host}/${found.repo}`}
            target="_blank"
            rel="noopener noreferrer"
          >
            <ExternalLink size={14} aria-hidden /> Open on GitHub
          </a>
        )}
      </header>
      {stored.loading && !stored.data && <LoadingState label="Loading the repository…" rows={5} />}
      {stored.error &&
        (stored.data ? (
          <StaleNotice onRetry={stored.reload} />
        ) : (
          <LoadError message={stored.error} onRetry={stored.reload} />
        ))}
      {stored.data && !found && (
        <div className="empty">
          <h2 className="empty__title">Not connected</h2>
          <p>This project has no repository of that name.</p>
          <a className="btn" href={routeHref.integrations}>
            See the connected repositories
          </a>
        </div>
      )}
      {found && stored.data && (
        <>
          <RepoAccess link={found} reload={stored.reload} />
          <RepoLabel repo={found.repo} hasFolder={Boolean(found.workspace)} />
          <ReviewPull repo={found.repo} />
          <ImportPlanning repo={found.repo} />
          <RepoSettingsForm link={found} defaults={stored.data.defaults} reload={stored.reload} />
          <Disconnect link={found} />
        </>
      )}
    </div>
  );
}

function Disconnect({ link }: { link: ConnectedRepo }) {
  const [error, setError] = useState<string | null>(null);
  const disconnect = async () => {
    const confirmed = await confirmAction({
      message: `Disconnect ${link.repo}? Its settings here are forgotten. Nothing on GitHub or on disk is deleted.`,
      confirmLabel: "Disconnect repository",
      tone: "danger",
    });
    if (!confirmed) return;
    setError(null);
    try {
      await api.disconnectRepository(link.repo);
      forget(`repo-settings.${link.repo}`);
      toast(`Disconnected ${link.repo}`);
      navigate(routeHref.integrations);
    } catch (err) {
      setError(errorMessage(err));
    }
  };
  return (
    <section className="panel repo-disconnect" aria-labelledby="repo-disconnect">
      <div>
        <h2 className="panel__title" id="repo-disconnect">
          Disconnect
        </h2>
        <p className="field__hint">
          Forgets the link and these settings. Nothing on GitHub or on disk is deleted.
        </p>
        {error && (
          <p dir="auto" className="field__error" role="alert">
            {error}
          </p>
        )}
      </div>
      <button type="button" className="btn btn--danger" onClick={() => void disconnect()}>
        <Unplug size={14} aria-hidden /> Disconnect repository
      </button>
    </section>
  );
}
