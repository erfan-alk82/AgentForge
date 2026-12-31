import { CopyButton } from "./ui/CopyButton";
import Markdown, { type Components } from "react-markdown";
import gfm from "remark-gfm";
import "./answer.css";

// Keep English controls outside the direction boundary. Never fetch model-supplied images.
const blocks: Components = {
  p: ({ children }) => <p className="msg__text" dir="auto">{children}</p>,
  li: ({ children }) => <li dir="auto">{children}</li>,
  blockquote: ({ children }) => <blockquote dir="auto">{children}</blockquote>,
  th: ({ children }) => <th dir="auto">{children}</th>,
  td: ({ children }) => <td dir="auto">{children}</td>,
  h1: ({ children }) => <h2 dir="auto">{children}</h2>,
  h2: ({ children }) => <h3 dir="auto">{children}</h3>,
  h3: ({ children }) => <h4 dir="auto">{children}</h4>,
  h4: ({ children }) => <h5 dir="auto">{children}</h5>,
  h5: ({ children }) => <h6 dir="auto">{children}</h6>,
  h6: ({ children }) => <h6 dir="auto">{children}</h6>,
  code: ({ children }) => <code dir="ltr">{children}</code>,
  pre: ({ node, children }) => {
    const code = node?.children[0];
    const value = code?.type === "element" ? code.children[0] : null;
    const language = code?.type === "element" ? code.properties.className : null;
    return (
      <div className="msg__codeblock" dir="ltr">
        <div className="msg__codehead">
          <span>{Array.isArray(language) ? String(language[0]).replace(/^language-/, "") : "code"}</span>
          {value?.type === "text" && (
            <CopyButton text={value.value.replace(/\n$/, "")} what="code" showLabel className="msg__action" />
          )}
        </div>
        <pre className="code-block" dir="ltr">{children}</pre>
      </div>
    );
  },
  a: ({ href, children }) =>
    href && /^(https?:|mailto:)/i.test(href)
      ? <a dir="auto" href={href} target="_blank" rel="noopener noreferrer">{children}</a>
      : <bdi>{children}</bdi>,
  img: ({ alt }) => <bdi>{alt}</bdi>,
};

export function Answer({ text }: { text: string }) {
  return (
    <div className="answer">
      <Markdown remarkPlugins={[gfm]} components={blocks}>{text}</Markdown>
    </div>
  );
}
