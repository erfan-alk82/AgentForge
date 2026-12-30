import { describe, expect, it } from "vitest";
import type { ConnectedRepo } from "../api/types";
import {
  draftProblems,
  expiryInWords,
  fromDraft,
  inheritedDraft,
  isSameDraft,
  repoName,
  repoState,
  toDraft,
  tokenExpiry,
} from "./repositories";

const RIGHTS = {
  private: true,
  read_code: true,
  push: true,
  read_issues: true,
  read_pulls: true,
  read_checks: true,
};
const HEALTH = {
  checked_at: "2026-12-20T10:00:00Z",
  error: null,
  rate_remaining: 10,
  token_expires: "2027-02-01 00:00:00 UTC",
};
const repo = (change: Partial<ConnectedRepo> = {}): ConnectedRepo => ({
  repo: "octo/app",
  workspace: null,
  default_branch: "main",
  rights: RIGHTS,
  health: HEALTH,
  settings: {},
  ...change,
});

describe("repository state", () => {
  it("puts a failed check before the rights read earlier", () => {
    expect(repoState(repo()).label).toBe("Ready");
    expect(repoState(repo({ rights: null })).label).toBe("Not checked yet");
    expect(repoState(repo({ rights: { ...RIGHTS, push: false } })).label).toBe("Rights missing");
    expect(repoState(repo({ rights: { ...RIGHTS, read_code: false } })).label).toBe("No access");
    expect(repoState(repo({ health: { ...HEALTH, error: "Bad credentials" } })).label).toBe(
      "Last check failed",
    );
  });

  it("takes the token's end from the newest check", () => {
    const older = repo({
      health: { ...HEALTH, checked_at: "2026-11-01T10:00:00Z", token_expires: "2026-12-01" },
    });
    expect(tokenExpiry([older, repo()])).toBe(HEALTH.token_expires);
    expect(tokenExpiry([repo({ health: null })])).toBeNull();
  });

  it("warns two weeks before the token ends", () => {
    const at = (day: string) => Date.parse(`${day}T00:00:00Z`);
    expect(expiryInWords(HEALTH.token_expires, at("2026-12-20")).isSoon).toBe(false);
    expect(expiryInWords(HEALTH.token_expires, at("2027-01-31"))).toEqual({
      text: "Token expires in 1 day",
      isSoon: true,
    });
    expect(expiryInWords(HEALTH.token_expires, at("2027-02-02")).text).toMatch(/^Token expired/);
    expect(expiryInWords("someday").text).toBe("Token expires someday");
  });
});

describe("repository names", () => {
  it.each([
    ["octo/app", "octo/app"],
    [" https://github.com/octo/app/ ", "octo/app"],
    ["https://github.com/octo/app.git", "octo/app"],
    ["git@github.example.com:octo/app.git", "octo/app"],
  ])("reads %s", (typed, name) => expect(repoName(typed)).toBe(name));
});

describe("repository settings", () => {
  it("falls back to the project's choices, then to the built-in ones", () => {
    const inherited = inheritedDraft({ base_branch: "develop", actions: { push: "off" } });
    expect(inherited.base_branch).toBe("develop");
    expect(inherited.branch_pattern).toBe("agentforge/{slug}-{id}");
    expect(inherited.actions).toMatchObject({ push: "off", open_prs: "ask" });
  });

  it("sees a change only where something else would be stored", () => {
    const draft = toDraft({ labels: ["a", "b"], actions: { push: "off", read: "ask" } });
    expect(isSameDraft(draft, { ...draft, labels: "a,b ", actions: { read: "ask", push: "off" } })).toBe(true);
    expect(isSameDraft(draft, { ...draft, labels: "a" })).toBe(false);
  });

  it("says at the field what the server would refuse", () => {
    const draft = toDraft({});
    expect(draftProblems(draft)).toEqual({});
    const problems = draftProblems({
      ...draft,
      base_branch: "bad..name",
      branch_pattern: "agents/{slug}",
      commit_style: "feat",
    });
    expect(Object.keys(problems)).toEqual(["base_branch", "branch_pattern", "commit_style"]);
  });

  it("stores empty fields as not said", () => {
    expect(fromDraft(toDraft({}))).toMatchObject({ base_branch: null, labels: null, actions: {} });
  });
});
