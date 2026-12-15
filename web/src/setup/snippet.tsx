import { Copy } from "lucide-react";
import type { TokenStream } from "prismjs";
import Prism from "prismjs/components/prism-core.js";
import "prismjs/components/prism-bash.js";
import "prismjs/components/prism-python.js";
import { Fragment, useMemo, useState, type ReactNode } from "react";

// Render tokens through React and leave Prism's document-wide scanning off.
Prism.manual = true;

/** Highlight a Shell or Python sample and copy its original text. */
export function SetupSnippet({
  label,
  source,
  language,
}: {
  label: string;
  source: string;
  language: "bash" | "python";
}) {
  const highlighted = useMemo(() => {
    const grammar = Prism.languages[language];
    return grammar ? renderSyntax(Prism.tokenize(source, grammar)) : source;
  }, [source, language]);
  const [copyStatus, setCopyStatus] = useState<"idle" | "copied" | "failed">(
    "idle",
  );
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(source);
      setCopyStatus("copied");
    } catch {
      setCopyStatus("failed");
    }
  };

  return (
    <div className="setup-snippet" data-single-line={!source.includes("\n")}>
      <pre className="mono">
        <code>{highlighted}</code>
      </pre>
      <button
        className="button quiet min-w-21"
        type="button"
        aria-label={`Copy ${label}`}
        onClick={() => void copy()}
      >
        <Copy size={14} aria-hidden="true" />
        {copyStatus === "copied" ? "Copied" : "Copy"}
      </button>
      <p
        role="status"
        className={
          copyStatus === "failed"
            ? "col-span-full text-sm text-muted"
            : "sr-only"
        }
      >
        {copyStatus === "copied" && "Copied"}
        {copyStatus === "failed" && "Select and copy the snippet."}
      </p>
    </div>
  );
}

function renderSyntax(tokens: TokenStream): ReactNode {
  if (typeof tokens === "string") return tokens;
  if (Array.isArray(tokens))
    return tokens.map((token, index) => (
      <Fragment key={index}>{renderSyntax(token)}</Fragment>
    ));

  const classes = ["token", tokens.type, tokens.alias]
    .flat()
    .join(" ")
    .trimEnd();
  return <span className={classes}>{renderSyntax(tokens.content)}</span>;
}
