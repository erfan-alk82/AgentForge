import { routeHref } from "../hooks/useHashRoute";
import "./BrandMark.css";

export function BrandMark() {
  return (
    <a className="brand" href={routeHref.newTask}>
      <img className="brand__wordmark" src="/brand/light.svg" alt="AgentForge" />
    </a>
  );
}
