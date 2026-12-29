import type { IssueRef } from "../api/types";

/** An issue's address, or owner/name#12. */
export function parseIssueRef(text: string): IssueRef | null {
  const value = text.trim();
  const found =
    /^https?:\/\/[^/]+\/([\w.-]+\/[\w.-]+)\/issues\/(\d+)(?:[/?#].*)?$/.exec(value) ??
    /^([\w.-]+\/[\w.-]+)#(\d+)$/.exec(value);
  return found ? { repo: found[1], number: Number(found[2]) } : null;
}

export const issueName = (issue: IssueRef) => `${issue.repo}#${issue.number}`;
