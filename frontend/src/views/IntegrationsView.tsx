import { api } from "../api/client";
import { GitHubConnections } from "../components/GitHubConnections";
import { GitHubAccount } from "../components/integrations/GitHubAccount";
import { McpServers } from "../components/McpServers";
import { Repositories } from "../components/Repositories";
import { useResource } from "../hooks/useResource";
import { tokenExpiry } from "../lib/repositories";

/** The services agents work with: the GitHub account, its repositories, and MCP servers. */
export function IntegrationsView() {
  const status = useResource(api.githubStatus);
  const repositories = useResource(api.listRepositories);
  const tools = useResource(api.listTools);
  const repos = repositories.data?.repos ?? [];
  const isConnected = status.data?.connected ?? false;

  return (
    <div className="page page--integrations">
      <header className="page__header">
        <div>
          <h1 className="page__title">Integrations</h1>
          <p className="page__lede">
            Services agents can work with, on your behalf and with your approval.
          </p>
        </div>
      </header>
      <GitHubAccount
        status={status}
        tools={(tools.data ?? []).filter((tool) => tool.integration === "github")}
        expires={isConnected ? tokenExpiry(repos) : null}
        onChanged={() => Promise.all([status.reload(), repositories.reload()])}
      />
      {isConnected && <GitHubConnections />}
      {/* Without a token the connected repositories still have rules worth seeing. */}
      {(isConnected || (status.data && repos.length > 0)) && <Repositories stored={repositories} />}
      <McpServers />
    </div>
  );
}
