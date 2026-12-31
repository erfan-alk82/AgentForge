import type { PackageNeed } from "../api/types";

/** What a package needs that the person has to set up themselves. */
export function PackageNeeds({ missing }: { missing?: PackageNeed[] }) {
  if (!missing?.length) return null;
  return (
    <div className="notice notice--info" role="status">
      <div>
        <p>Set these up yourself before using it:</p>
        <ul>
          {missing.map((need) => (
            <li key={`${need.kind}-${need.name}`}>
              {need.kind} <strong dir="auto">{need.name}</strong>: {need.detail}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
