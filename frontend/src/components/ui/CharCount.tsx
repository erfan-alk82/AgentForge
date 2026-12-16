/** "312 / 4,000" under a length-limited field; turns into a warning near the limit. */
export function CharCount({ length, max }: { length: number; max: number }) {
  const isNear = length >= max * 0.9;
  return (
    <span className="char-count" data-near={isNear}>
      {length.toLocaleString()} / {max.toLocaleString()}
      <span className="visually-hidden"> characters</span>
    </span>
  );
}
