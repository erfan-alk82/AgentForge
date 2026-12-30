import { Check } from "lucide-react";
import { SPEC_STEPS } from "../../lib/specs";

/** The way from an idea to finished work, and how far this spec has come. */
export function SpecSteps({ current }: { current: number }) {
  return (
    <ol className="spec-steps" aria-label="Progress">
      {SPEC_STEPS.map((step, index) => {
        const state = index < current ? "done" : index === current ? "current" : "next";
        return (
          <li
            key={step}
            className="spec-steps__item"
            data-state={state}
            aria-current={state === "current" ? "step" : undefined}
          >
            <span className="spec-steps__mark" aria-hidden>
              {state === "done" ? <Check size={14} /> : index + 1}
            </span>
            <span className="spec-steps__name">
              {step}
              {state === "done" && <span className="visually-hidden"> (done)</span>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
