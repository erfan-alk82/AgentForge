import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { CatalogSkill, SkillPreview } from "../api/types";
import { matchesQuery, PreviewDrawer, shortRef } from "./SkillMarketplace";
import { validateSource } from "./SkillSources";

const SKILL: CatalogSkill = {
  source: "team",
  name: "deploy",
  url: "https://example.test/deploy.md",
  description: "Ship safely",
  author: "Ops team",
  license: "Apache-2.0",
  tags: ["devops"],
  installed: false,
};

describe("marketplace helpers", () => {
  it("matches every word across name, description, author and tags", () => {
    expect(matchesQuery(SKILL, "")).toBe(true);
    expect(matchesQuery(SKILL, "ship DEVOPS")).toBe(true);
    expect(matchesQuery(SKILL, "ops")).toBe(true);
    expect(matchesQuery(SKILL, "ship python")).toBe(false);
  });

  it("shortens commit hashes but keeps versions", () => {
    expect(shortRef("a".repeat(40))).toBe("aaaaaaa");
    expect(shortRef("1.2.0")).toBe("1.2.0");
    expect(shortRef(null)).toBeNull();
  });

  it("validates new sources", () => {
    expect(validateSource({ name: "A", kind: "github", location: "acme/skills" })).toBeNull();
    expect(
      validateSource({ name: "A", kind: "github", location: "https://github.com/acme/skills/" }),
    ).toBeNull();
    expect(validateSource({ name: "A", kind: "github", location: "acme" })).toMatch(/owner/);
    expect(validateSource({ name: "A", kind: "registry", location: "ftp://x" })).toMatch(/http/);
    expect(validateSource({ name: " ", kind: "folder", location: "D:\\x" })).toMatch(/name/);
  });
});

describe("PreviewDrawer", () => {
  it("shows source, licence, version and warnings before install", () => {
    const preview: SkillPreview = {
      ...SKILL,
      body: "# Deploy",
      ref: "1.2.0",
      warnings: ["Contains shell commands."],
    };
    render(
      <PreviewDrawer
        preview={preview}
        sourceName="Team registry"
        onClose={vi.fn()}
        onInstalled={vi.fn()}
      />,
    );
    expect(screen.getByText("Team registry")).toBeInTheDocument();
    expect(screen.getByText("Apache-2.0")).toBeInTheDocument();
    expect(screen.getByText("1.2.0")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("Contains shell commands.");
  });
});
