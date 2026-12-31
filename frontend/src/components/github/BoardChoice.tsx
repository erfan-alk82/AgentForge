import { useState } from "react";
import { api, errorMessage } from "../../api/client";
import type { Provider } from "../../api/types";
import { navigate, routeHref } from "../../hooks/useHashRoute";
import { toast } from "../../lib/toast";
import { showTaskBoard } from "../../lib/specs";
import { ProviderChoice } from "./ProviderChoice";

type Props = {
  repo: string;
  chosen: number[];
  providers: readonly Provider[];
  provider: string;
  onProvider: (id: string) => void;
  onAdded: () => void;
};

/** The chosen issues, on their way to the task board. */
export function BoardChoice({ repo, chosen, providers, provider, onProvider, onAdded }: Props) {
  const [isAdding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const add = async () => {
    setAdding(true);
    setError(null);
    try {
      const tasks = await api.addIssuesToBoard(repo, chosen, provider);
      toast(`${tasks.length} on the task board`);
      onAdded();
      showTaskBoard();
      navigate(routeHref.specs);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setAdding(false);
    }
  };
  return (
    <div className="panel stack" role="region" aria-label="Chosen issues">
      <ProviderChoice providers={providers} value={provider} onChange={onProvider} />
      {error && (
        <div dir="auto" className="notice notice--error" role="alert">
          {error}
        </div>
      )}
      <p className="field__hint">
        Each becomes a task without a specification. An issue waits for the chosen issues that block
        it. Nothing starts.
      </p>
      <div className="form-actions">
        <button
          type="button"
          className="btn btn--primary"
          disabled={isAdding || !provider}
          aria-busy={isAdding}
          onClick={() => void add()}
        >
          Add {chosen.length} to the task board
        </button>
      </div>
    </div>
  );
}
