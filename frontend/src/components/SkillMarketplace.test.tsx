import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { CatalogSkill, SkillPreview } from "../api/types";
import { checkRef, matchesQuery, PreviewDrawer, shortRef, sortSkills } from "./SkillMarketplace";
import { validatePublish } from "./SkillPublish";
import { validateSource } from "./SkillSources";

const SKILL: CatalogSkill = {
  source: "team",
  name: "deploy",
  url: "https://example.test/deploy.md",
  description: "Ship safely",
  author: "Ops team",
  license: "Apache-2.0",
  tags: ["devops"],
  updated_at: null,
  popularity: null,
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

describe("sorting, pins and publishing", () => {
  const skills: CatalogSkill[] = [
    { ...SKILL, name: "c", popularity: 2, updated_at: "2026-03-01" },
    { ...SKILL, name: "a" },
    { ...SKILL, name: "b", popularity: 9, updated_at: "2026-01-01" },
  ];

  it("sorts by name, popularity or date with unknowns last", () => {
    expect(sortSkills(skills, "name").map((s) => s.name)).toEqual(["a", "b", "c"]);
    expect(sortSkills(skills, "popularity").map((s) => s.name)).toEqual(["b", "c", "a"]);
    expect(sortSkills(skills, "updated").map((s) => s.name)).toEqual(["c", "b", "a"]);
  });

  it("checks pin refs and publish targets", () => {
    expect(checkRef("")).toBeNull();
    expect(checkRef("v1.2.0")).toBeNull();
    expect(checkRef("../main")).toMatch(/tag/);
    expect(validatePublish({ repo: "me/skills", branch: "main", path: "skills" })).toEqual({});
    const bad = validatePublish({ repo: "me", branch: "", path: "../x" });
    expect(Object.keys(bad).sort()).toEqual(["branch", "path", "repo"]);
  });
});

describe("PreviewDrawer", () => {
  it("shows source, licence, version and warnings before install", () => {
    const preview: SkillPreview = {
      ...SKILL,
      body: "# Deploy",
      ref: "1.2.0",
      warnings: ["Contains shell commands."],
      findings: [{ severity: "low", reason: "Contains shell commands.", excerpt: "```bash" }],
    };
    render(
      <PreviewDrawer
        preview={preview}
        sourceName="Team registry"
        canPin={false}
        onClose={vi.fn()}
        onInstalled={vi.fn()}
      />,
    );
    expect(screen.getByText("Team registry")).toBeInTheDocument();
    expect(screen.getByText("Apache-2.0")).toBeInTheDocument();
    expect(screen.getByText("1.2.0")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("Contains shell commands.");
  });

  it("pins an install to a tag on GitHub sources", async () => {
    const user = userEvent.setup();
    const preview: SkillPreview = {
      ...SKILL,
      body: "# Deploy",
      ref: null,
      warnings: [],
      findings: [],
    };
    render(
      <PreviewDrawer
        preview={preview}
        sourceName="Acme"
        canPin
        onClose={vi.fn()}
        onInstalled={vi.fn()}
      />,
    );
    await user.type(screen.getByLabelText(/Pin to a version/), "../bad");
    expect(screen.getByRole("button", { name: /Install \.\.\/bad/ })).toBeDisabled();
    await user.clear(screen.getByLabelText(/Pin to a version/));
    await user.type(screen.getByLabelText(/Pin to a version/), "v1.0");
    expect(screen.getByRole("button", { name: "Install v1.0" })).toBeEnabled();
  });
});
