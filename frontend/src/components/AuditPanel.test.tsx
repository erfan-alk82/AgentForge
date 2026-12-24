import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { AuditEntry } from "../api/types";
import { AuditTable } from "./AuditPanel";

const ENTRY: AuditEntry = {
  id: 1,
  at: "2026-12-24T10:00:00Z",
  actor: "local",
  agent: "executor",
  run_id: "r1",
  action: "run_command",
  detail: "git status",
  decision: "approved",
  approved_by: "olga",
  outcome: "not_run",
  duration_ms: 1500,
};

describe("AuditTable", () => {
  it("shows who did what, how it was decided and how it ended", () => {
    render(<AuditTable entries={[ENTRY]} />);
    expect(screen.getByText("git status")).toBeInTheDocument();
    expect(screen.getByText("by olga")).toBeInTheDocument();
    expect(screen.getByText("not run")).toBeInTheDocument();
  });

  it("says when there is nothing yet", () => {
    render(<AuditTable entries={[]} />);
    expect(screen.getByText(/Nothing yet/)).toBeInTheDocument();
  });
});
