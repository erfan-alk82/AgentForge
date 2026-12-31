import { useId, useRef, useState, type FormEvent } from "react";
import type { SpecQuestionRound } from "../../api/types";
import { useKeptState } from "../../lib/persist";

const ANSWER_MAX = 2000;

/** The open questions. Answers are kept while the person looks something up elsewhere. */
export function Questions({
  round,
  keepAs,
  busy,
  onAnswer,
}: {
  round: SpecQuestionRound;
  /** Where unsent answers are kept. */
  keepAs: string;
  busy: boolean;
  onAnswer: (answers: string[]) => unknown;
}) {
  const id = useId();
  const formRef = useRef<HTMLFormElement>(null);
  const [kept, setAnswers] = useKeptState<string[]>(keepAs, []);
  const [wasTried, setTried] = useState(false);
  const answers = round.questions.map((_, index) => kept[index] ?? "");
  const answered = answers.filter((answer) => answer.trim()).length;
  const set = (at: number, value: string) =>
    setAnswers(answers.map((answer, index) => (index === at ? value : answer)));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const missing = answers.findIndex((answer) => !answer.trim());
    if (missing === -1) {
      onAnswer(answers);
      return;
    }
    setTried(true);
    formRef.current?.querySelectorAll<HTMLInputElement>("input")[missing]?.focus();
  };

  return (
    <form ref={formRef} className="stack" onSubmit={submit} noValidate>
      {round.questions.map((question, index) => {
        const isMissing = wasTried && !answers[index].trim();
        return (
          <div className="field spec-question" key={index}>
            <label dir="auto" className="field__label" htmlFor={`${id}-${index}`}>
              {question.text}
            </label>
            {question.choices.length > 0 && (
              <div
                className="spec-choices"
                role="group"
                aria-label={`Suggested answers: ${question.text}`}
              >
                {question.choices.map((choice) => (
                  <button
                    key={choice}
                    className="chip"
                    type="button"
                    aria-pressed={answers[index] === choice}
                    onClick={() => set(index, choice)}
                  >
                    {choice}
                  </button>
                ))}
              </div>
            )}
            <input
              id={`${id}-${index}`}
              className="input"
              maxLength={ANSWER_MAX}
              autoComplete="off"
              placeholder={question.choices.length > 0 ? "Pick one or write your own" : undefined}
              value={answers[index]}
              aria-invalid={isMissing || undefined}
              aria-describedby={isMissing ? `${id}-${index}-error` : undefined}
              onChange={(event) => set(index, event.target.value)}
            />
            {isMissing && (
              <span className="field__error" id={`${id}-${index}-error`}>
                Answer this question. “Not sure, you decide” is fine too.
              </span>
            )}
          </div>
        );
      })}
      <div className="form-actions">
        <button className="btn btn--primary" type="submit" disabled={busy} aria-busy={busy}>
          Send answers
        </button>
        <span className="field__hint" role="status">
          {answered} of {answers.length} answered
        </span>
      </div>
    </form>
  );
}
