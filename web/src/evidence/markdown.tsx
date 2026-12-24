import { useId } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** Render recorded answer text without evaluating HTML or loading remote media. */
export function RecordedMarkdown({ text }: { text: string }) {
  const id = useId();
  return (
    <div className="recorded-markdown">
      <Markdown
        skipHtml
        remarkPlugins={[remarkGfm]}
        remarkRehypeOptions={{ clobberPrefix: `answer-${id}-` }}
        components={{
          a: ({ href, children }) =>
            href ? (
              <a href={href} rel="noreferrer">
                {children}
              </a>
            ) : (
              <span>{children}</span>
            ),
          img: ({ alt }) => <span>{alt ? `Image: ${alt}` : "Image"}</span>,
          table: ({ children }) => (
            <div className="markdown-table" tabIndex={0}>
              <table>{children}</table>
            </div>
          ),
        }}
      >
        {text}
      </Markdown>
    </div>
  );
}
