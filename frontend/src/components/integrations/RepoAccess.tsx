import { useState } from "react";
import { Check, RefreshCw, X } from "lucide-react";
import { api, errorMessage } from "../../api/client";
import type { ConnectedRepo } from "../../api/types";
import { relativeTime } from "../../lib/format";
import { expiryInWords, RIGHTS } from "../../lib/repositories";

/** What the saved token may do in this repository, and what a missing right stops. */
export function RepoAccess({
  link,
  reload,
}: {
  link: ConnectedRepo;
  reload: () => Promise<unknown>;
}) {
  const [error, setError] = useState<string | null>(null);
  const [isChecking, setChecking] = useState(false);
  const { rights, health } = link;
  const failure = error ?? health?.error ?? null;
  const expiry = health?.token_expires ? expiryInWords(health.token_expires) : null;

  const check = async () => {
    setChecking(true);
    setError(null);
    try {
      await api.checkRepository(link.repo);
      await reload();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setChecking(false);
    }
  };

  return (
    <section className="panel stack" aria-labelledby="repo-access">
      <div className="integration__head">
        <h2 className="panel__title integration__title" id="repo-access">
          Access
        </h2>
        <div className="integration__actions">
          <button
            type="button"
            className="btn"
            disabled={isChecking}
            aria-busy={isChecking}
            onClick={() => void check()}
          >
            <RefreshCw size={14} aria-hidden /> {isChecking ? "Checking…" : "Check again"}
          </button>
        </div>
      </div>
      {failure && (
        <div className="notice notice--error" role="alert">
          The last check failed: {failure}
        </div>
      )}
      {rights ? (
        <ul className="rights">
          {RIGHTS.map(({ key, label, without }) => (
            <li key={key} className="right" data-has={rights[key]}>
              {rights[key] ? (
                <Check size={16} aria-label="Allowed:" />
              ) : (
                <X size={16} aria-label="Missing:" />
              )}
              <span>
                {label}
                {!rights[key] && <span className="right__without"> – {without}</span>}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="field__hint">Not checked yet. Check to see what the token may do here.</p>
      )}
      {health && (
        <p className="field__hint" role="status">
          Checked {relativeTime(health.checked_at)}
          {health.rate_remaining !== null &&
            ` · ${health.rate_remaining.toLocaleString()} GitHub requests left`}
          {expiry && ` · ${expiry.text}`}
        </p>
      )}
      {rights && RIGHTS.some(({ key }) => !rights[key]) && (
        <p className="field__hint">
          To add a right, change the token on GitHub, then check again.
        </p>
      )}
    </section>
  );
}
