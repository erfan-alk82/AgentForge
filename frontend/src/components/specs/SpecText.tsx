import { Square, SquareCheck } from "lucide-react";
import { specBlocks, type SpecBlock } from "../../lib/specText";

/** The spec file as a document to read. Built from React elements, never from raw HTML. */
export function SpecText({ source, title }: { source: string; title: string }) {
  const blocks = specBlocks(source);
  const [first] = blocks;
  // The page already shows the title.
  const isTitle = first?.kind === "heading" && first.level === 1 && first.text === title;
  return (
    <div className="spec-text">
      {(isTitle ? blocks.slice(1) : blocks).map((block, index) => (
        <Block key={index} block={block} />
      ))}
    </div>
  );
}

function Block({ block }: { block: SpecBlock }) {
  if (block.kind === "heading") {
    return block.level <= 2 ? (
      <h4 className="spec-text__heading">
        <Inline text={block.text} />
      </h4>
    ) : (
      <h5 className="spec-text__heading spec-text__heading--small">
        <Inline text={block.text} />
      </h5>
    );
  }
  if (block.kind === "code") {
    return (
      <pre className="spec-text__code" tabIndex={0}>
        {block.text}
      </pre>
    );
  }
  if (block.kind === "text") {
    return (
      <p>
        <Inline text={block.text} />
      </p>
    );
  }
  const items = block.items.map((item, index) => (
    <li key={index} data-depth={item.depth} data-check={item.checked !== undefined || undefined}>
      {item.checked !== undefined &&
        (item.checked ? <SquareCheck size={16} aria-label="Met" /> : <Square size={16} aria-hidden />)}
      <span>
        <Inline text={item.text} />
      </span>
    </li>
  ));
  return block.isOrdered ? <ol start={block.start}>{items}</ol> : <ul>{items}</ul>;
}

function Inline({ text }: { text: string }) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/).map((part, index) => {
    if (/^\*\*[^*]+\*\*$/.test(part)) return <strong key={index}>{part.slice(2, -2)}</strong>;
    if (/^`[^`]+`$/.test(part)) return <code key={index}>{part.slice(1, -1)}</code>;
    return part;
  });
}
