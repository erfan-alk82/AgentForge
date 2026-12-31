import type { Spec } from "../../api/types";

/** What has been settled before there is a spec: the request, the answers and the notes. */
export function SpecRecord({ spec }: { spec: Spec }) {
  const answered = spec.rounds.flatMap((round) =>
    round.questions
      .map((question, index) => ({ question: question.text, answer: round.answers[index] }))
      .filter((pair) => pair.answer),
  );
  return (
    <div className="spec-text">
      <h3 className="spec-text__heading">What you asked for</h3>
      <p>{spec.request}</p>
      {answered.length > 0 && (
        <>
          <h3 className="spec-text__heading">What you answered</h3>
          <dl className="spec-answers">
            {answered.map((pair, index) => (
              <div key={index}>
                <dt>{pair.question}</dt>
                <dd>{pair.answer}</dd>
              </div>
            ))}
          </dl>
        </>
      )}
      {spec.feedback.length > 0 && (
        <>
          <h3 className="spec-text__heading">Your notes</h3>
          <ul>
            {spec.feedback.map((note, index) => (
              <li key={index} data-depth={0}>
                <span dir="auto">{note}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
