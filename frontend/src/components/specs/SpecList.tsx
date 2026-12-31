import type { Spec } from "../../api/types";
import { relativeTime } from "../../lib/format";
import { specStatus } from "../../lib/specs";

/** The project's specs: the ones that wait for somebody first, then the agreed ones. */
export function SpecList({
  specs,
  selectedId,
  onSelect,
}: {
  specs: Spec[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  const groups = [
    { title: "Not agreed yet", rows: specs.filter((spec) => spec.status !== "approved") },
    { title: "Approved", rows: specs.filter((spec) => spec.status === "approved") },
  ].filter((group) => group.rows.length > 0);

  return (
    <nav className="spec-list" aria-label="Specs">
      {groups.map((group) => (
        <section key={group.title}>
          <h2 className="section-title spec-list__title">
            {group.title} <span className="count">{group.rows.length}</span>
          </h2>
          <ul>
            {group.rows.map((spec) => {
              const status = specStatus(spec.status);
              return (
                <li key={spec.id}>
                  <button
                    type="button"
                    className="spec-row"
                    data-spec={spec.id}
                    aria-current={spec.id === selectedId ? "true" : undefined}
                    onClick={() => onSelect(spec.id)}
                  >
                    <span dir="auto" className="spec-row__name">{spec.title}</span>
                    <span className="spec-row__meta">
                      {spec.status !== "approved" && (
                        <span dir="auto" className="badge" data-status={status.tone}>
                          {status.label}
                        </span>
                      )}
                      <time dateTime={spec.updated_at}>{relativeTime(spec.updated_at)}</time>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </nav>
  );
}
