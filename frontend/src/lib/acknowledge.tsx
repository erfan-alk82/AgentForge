/** Saving something the security scan flagged: show the findings and ask first. */

import { ApiError } from "../api/client";
import type { SkillFinding } from "../api/types";
import { SkillFindings } from "../components/SkillFindings";
import { confirmAction } from "./confirm";

type Review = { digest: string; findings: SkillFinding[] };

function reviewNeeded(error: unknown): Review | null {
  if (!(error instanceof ApiError) || error.code !== "skill_needs_confirmation") return null;
  return (error.details as Review | undefined) ?? null;
}

/**
 * Runs `save`; if the server refuses it for serious findings, shows them and, once
 * confirmed, runs it again acknowledging exactly the content that was shown.
 * Resolves to null when the user cancels.
 */
export async function withAcknowledgement<T>(
  confirmLabel: string,
  save: (acknowledged?: string) => Promise<T>,
): Promise<T | null> {
  try {
    return await save();
  } catch (error) {
    const review = reviewNeeded(error);
    if (!review) throw error;
    const confirmed = await confirmAction({
      message: "The security scan found instructions that could be harmful. Read them first.",
      details: <SkillFindings findings={review.findings} />,
      confirmLabel,
      tone: "danger",
    });
    return confirmed ? save(review.digest) : null;
  }
}
