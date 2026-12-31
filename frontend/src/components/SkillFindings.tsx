import type { SkillFinding } from "../api/types";

const LABEL: Record<SkillFinding["severity"], string> = {
  high: "Serious",
  medium: "Check",
  low: "Note",
};

/** What the security scan found: severity, reason and the text that matched. */
export function SkillFindings({ findings }: { findings: readonly SkillFinding[] }) {
  return (
    <ul className="skill-findings">
      {findings.map((f, index) => (
        <li key={`${index}-${f.excerpt}`} data-severity={f.severity}>
          <span dir="auto" className="tag">{LABEL[f.severity]}</span>{" "}
          {f.skill && <strong>{f.skill}: </strong>}
          {f.reason}
          <code>{f.excerpt}</code>
        </li>
      ))}
    </ul>
  );
}
