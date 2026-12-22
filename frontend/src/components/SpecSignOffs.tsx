import { api } from "../api/client";
import { routeHref } from "../hooks/useHashRoute";
import { useProjectEvents } from "../hooks/useProjectEvents";
import { useResource } from "../hooks/useResource";

/** Specs waiting for the owner, shown with the other decisions. Hidden when there are none. */
export function SpecSignOffs() {
  const specs = useResource(api.listSpecs);
  useProjectEvents(["spec."], specs.reload);
  const waiting = Array.isArray(specs.data)
    ? specs.data.filter((spec) => spec.status === "drafted")
    : [];
  if (waiting.length === 0) return null;

  return (
    <section className="panel stack" aria-labelledby="signoffs-title">
      <h2 className="panel__title" id="signoffs-title">
        Specs waiting for sign-off
      </h2>
      <ul className="stack">
        {waiting.map((spec) => (
          <li key={spec.id}>
            <a href={routeHref.specs}>{spec.title}</a>
          </li>
        ))}
      </ul>
    </section>
  );
}
