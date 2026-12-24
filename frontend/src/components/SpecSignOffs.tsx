import { ArrowRight, FileText } from "lucide-react";
import { api } from "../api/client";
import { routeHref } from "../hooks/useHashRoute";
import { useProjectEvents } from "../hooks/useProjectEvents";
import { useResource } from "../hooks/useResource";
import { writeKept } from "../lib/persist";
import { SPEC_SELECTED_KEY } from "../lib/specs";

/** Specs waiting for the owner, shown with the other decisions. Hidden when there are none. */
export function SpecSignOffs() {
  const specs = useResource(api.listSpecs);
  useProjectEvents(["spec."], specs.reload);
  const waiting = Array.isArray(specs.data)
    ? specs.data.filter((spec) => spec.status === "drafted")
    : [];
  if (waiting.length === 0) return null;

  return (
    <section className="signoffs" aria-labelledby="signoffs-title">
      <h2 className="section-title" id="signoffs-title">
        Specs waiting for sign-off
      </h2>
      {waiting.map((spec) => (
        <a
          key={spec.id}
          className="attention"
          href={routeHref.specs}
          onClick={() => writeKept(SPEC_SELECTED_KEY, spec.id)}
        >
          <FileText size={18} aria-hidden />
          <span className="attention__text">{spec.title}</span>
          <span className="attention__action">
            Review <ArrowRight size={16} aria-hidden />
          </span>
        </a>
      ))}
    </section>
  );
}
