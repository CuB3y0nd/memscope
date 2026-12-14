import {
  Component,
  lazy,
  Suspense,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import type { SourceDiagnostic } from "../../journal/specifications";
import { editorRange } from "./source";

const CodeEditor = lazy(() => import("./code-editor"));

/** One controlled buffer and its current display-only diagnostic. */
export type SourceEditorProps = {
  value: string;
  onChange: (value: string) => void;
  disabled: boolean;
  diagnostic: SourceDiagnostic | null;
  locate?: { from: number; to: number } | undefined;
};

/** Code entry, review diagnostics and plain text editing share one source buffer. */
export function SourceField({
  value,
  onChange,
  disabled,
  diagnostic,
}: Omit<SourceEditorProps, "locate">) {
  const [plainText, setPlainText] = useState(false);
  const [locate, setLocate] = useState<SourceEditorProps["locate"]>();
  const props = { value, onChange, disabled, diagnostic, locate };
  return (
    <section className="detail-stack" aria-labelledby="specification-heading">
      <div className="flex items-center justify-between gap-3">
        <h2 id="specification-heading">Specification</h2>
        <button
          type="button"
          className="button quiet"
          disabled={disabled}
          onClick={() => {
            setPlainText(!plainText);
          }}
        >
          {plainText ? "Use code editor" : "Use plain text"}
        </button>
      </div>
      {plainText ? (
        <PlainSource {...props} />
      ) : (
        <EditorBoundary fallback={<PlainSource {...props} />}>
          <Suspense fallback={<PlainSource {...props} />}>
            <CodeEditor {...props} />
          </Suspense>
        </EditorBoundary>
      )}
      {diagnostic && (
        <div className="notice error" role="alert">
          <button
            type="button"
            className="evidence-link"
            onClick={() => {
              setLocate(editorRange(value, diagnostic));
            }}
          >
            Line {diagnostic.line}, column {diagnostic.column}
          </button>
          <p>{diagnostic.message}</p>
        </div>
      )}
    </section>
  );
}

function PlainSource({ value, onChange, disabled, locate }: SourceEditorProps) {
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (!locate) return;
    input.current?.focus();
    input.current?.setSelectionRange(locate.from, locate.to);
  }, [locate]);
  return (
    <textarea
      ref={input}
      aria-label="MemSpec source"
      className="source-editor min-h-68 p-3 font-mono"
      spellCheck={false}
      value={value}
      readOnly={disabled}
      onChange={(event) => {
        onChange(event.currentTarget.value);
      }}
    />
  );
}

/** Keep the same authorized editing path if the richer editor cannot load. */
class EditorBoundary extends Component<
  { children: ReactNode; fallback: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}
