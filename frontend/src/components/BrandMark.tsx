import { routeHref } from "../hooks/useHashRoute";

export function BrandMark() {
  return (
    <a className="brand" href={routeHref.newTask}>
      <span className="brand__mark" aria-hidden>
        <svg width="16" height="16" viewBox="0 0 32 32">
          <path
            d="M9 23 16 8l7 15M12 18h8"
            stroke="currentColor"
            strokeWidth="3.5"
            fill="none"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </span>
      AgentForge
    </a>
  );
}
