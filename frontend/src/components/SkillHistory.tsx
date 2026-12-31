import { useState } from "react";
import { History, RotateCcw, XCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Skill, SkillVersion } from "../api/types";
import { useResource } from "../hooks/useResource";
import { withAcknowledgement } from "../lib/acknowledge";
import { Drawer } from "./Drawer";
import { shortRef } from "./SkillMarketplace";

type Props = {
  skill: Skill | null;
  sourceName: (id: string) => string;
  onClose: () => void;
  onRestored: () => Promise<void>;
};

function when(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
}

/** Earlier versions of a skill (before each update, edit or rollback); restore one. */
export function SkillHistory({ skill, sourceName, onClose, onRestored }: Props) {
  return (
    <Drawer
      isOpen={skill !== null}
      title={skill ? `History of ${skill.name}` : "History"}
      description="A version is kept before every update, edit or rollback (the last 10)."
      onClose={onClose}
      size="lg"
      footer={
        <button type="button" className="btn btn--ghost" onClick={onClose}>
          Close
        </button>
      }
    >
      {skill && (
        <VersionList key={skill.id} skill={skill} sourceName={sourceName} onRestored={onRestored} />
      )}
    </Drawer>
  );
}

function VersionList({
  skill,
  sourceName,
  onRestored,
}: {
  skill: Skill;
  sourceName: (id: string) => string;
  onRestored: () => Promise<void>;
}) {
  const versions = useResource(() => api.skillVersions(skill.id));
  const [open, setOpen] = useState<number | null>(null);
  const [restoring, setRestoring] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const restore = async (version: SkillVersion) => {
    setRestoring(version.id);
    setError(null);
    try {
      const saved = await withAcknowledgement("Restore anyway", (acknowledged) =>
        api.rollbackSkill(skill.id, version.id, acknowledged),
      );
      if (saved === null) return;
      await onRestored();
      await versions.reload();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setRestoring(null);
    }
  };

  if (versions.loading && !versions.data) return <p className="working">Loading history…</p>;
  if (versions.error && !versions.data) {
    return (
      <div className="notice notice--error" role="alert">
        <XCircle size={16} aria-hidden /> {versions.error}
      </div>
    );
  }
  const list = versions.data ?? [];
  return (
    <div className="stack">
      {error && (
        <p dir="auto" className="notice notice--error" role="alert">
          {error}
        </p>
      )}
      {list.length === 0 ? (
        <div className="empty">
          <History size={20} aria-hidden />
          <h2 className="empty__title">No earlier versions yet</h2>
          <p>A version is saved here the next time this skill is updated or edited.</p>
        </div>
      ) : (
        <ul className="version-list">
          {list.map((version) => {
            const ref = shortRef(version.source_ref);
            return (
              <li key={version.id}>
                <div className="version-row">
                  <div className="version-row__main">
                    <span>
                      {when(version.saved_at)}{" "}
                      <span dir="auto" className="tag">{sourceName(version.source)}</span>
                      {ref && <span className="mono field__hint"> {ref}</span>}
                    </span>
                    <span dir="auto" className="version-row__desc">{version.description}</span>
                  </div>
                  <div className="provider-row__actions">
                    <button
                      type="button"
                      className="btn btn--ghost"
                      aria-expanded={open === version.id}
                      onClick={() => setOpen(open === version.id ? null : version.id)}
                    >
                      {open === version.id ? "Hide" : "View"}
                    </button>
                    <button
                      type="button"
                      className="btn"
                      disabled={restoring !== null}
                      onClick={() => void restore(version)}
                    >
                      <RotateCcw size={15} aria-hidden />
                      {restoring === version.id ? "Restoring…" : "Restore"}
                    </button>
                  </div>
                </div>
                {open === version.id && <pre className="skill-body">{version.body}</pre>}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
