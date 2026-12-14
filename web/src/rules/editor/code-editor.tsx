import { defaultKeymap, history, historyKeymap } from "@codemirror/commands";
import {
  defaultHighlightStyle,
  StreamLanguage,
  syntaxHighlighting,
} from "@codemirror/language";
import { lintGutter, setDiagnostics } from "@codemirror/lint";
import { Compartment, EditorState, Transaction } from "@codemirror/state";
import {
  EditorView,
  highlightActiveLine,
  keymap,
  lineNumbers,
} from "@codemirror/view";
import { useEffect, useRef, useState } from "react";
import type { SourceEditorProps } from "./source-field";
import { editorRange } from "./source";

const memspec = StreamLanguage.define({
  token(stream) {
    if (stream.eatSpace()) return null;
    if (stream.match("//")) {
      stream.skipToEnd();
      return "comment";
    }
    if (stream.match(/^"(?:[^"\\]|\\.)*"?/)) return "string";
    if (
      stream.match(
        /^(?:rule|criterion|on|as|let|when|require|map|all|any|in|true|false)\b/,
      )
    )
      return "keyword";
    if (stream.match(/^\d+(?:\.\d+)?/)) return "number";
    if (stream.match(/^[A-Z][\w]*/)) return "typeName";
    if (!stream.match(/^[a-z_][\w]*/i)) stream.next();
    return null;
  },
});

const appearance = EditorView.theme({
  "&": { minHeight: "17rem", fontSize: "0.95rem", lineHeight: "1.6" },
  ".cm-scroller": { minHeight: "17rem", maxHeight: "min(60vh, 33rem)" },
  ".cm-gutters": {
    backgroundColor: "var(--color-canvas)",
    color: "var(--color-muted)",
    borderColor: "var(--color-rule)",
  },
  ".cm-activeLine": { backgroundColor: "var(--color-accent-bg)" },
  "&.cm-focused": {
    outline: "2px solid var(--color-accent)",
    outlineOffset: "-2px",
  },
});

/** Own one local CodeMirror document and release it when leaving the editor. */
export default function CodeEditor({
  value,
  onChange,
  disabled,
  diagnostic,
  locate,
}: SourceEditorProps) {
  const parent = useRef<HTMLDivElement>(null);
  const editor = useRef<EditorView | null>(null);
  const onEdit = useRef(onChange);
  const [initial] = useState(value);
  const [editable] = useState(() => new Compartment());

  useEffect(() => {
    onEdit.current = onChange;
  }, [onChange]);

  useEffect(() => {
    if (!parent.current) return;
    const view = new EditorView({
      parent: parent.current,
      state: EditorState.create({
        doc: initial,
        extensions: [
          appearance,
          memspec,
          syntaxHighlighting(defaultHighlightStyle),
          lineNumbers(),
          highlightActiveLine(),
          history(),
          lintGutter(),
          keymap.of([...defaultKeymap, ...historyKeymap]),
          EditorView.lineWrapping,
          EditorView.contentAttributes.of({
            "aria-label": "MemSpec source",
            spellcheck: "false",
          }),
          editable.of(EditorView.editable.of(true)),
          EditorView.updateListener.of((update) => {
            if (
              update.docChanged &&
              !update.transactions.some((transaction) =>
                transaction.annotation(Transaction.remote),
              )
            )
              onEdit.current(update.state.doc.toString());
          }),
        ],
      }),
    });
    editor.current = view;
    return () => {
      editor.current = null;
      view.destroy();
    };
  }, [editable, initial]);

  useEffect(() => {
    const view = editor.current;
    if (!view) return;
    const content = view.state.toText(value);
    if (!view.state.doc.eq(content)) {
      view.dispatch({
        changes: { from: 0, to: view.state.doc.length, insert: content },
        annotations: Transaction.remote.of(true),
      });
    }
  }, [value]);

  useEffect(() => {
    editor.current?.dispatch({
      effects: editable.reconfigure(EditorView.editable.of(!disabled)),
    });
  }, [disabled, editable]);

  useEffect(() => {
    const view = editor.current;
    if (!view) return;
    const range = diagnostic ? editorRange(value, diagnostic) : undefined;
    view.dispatch(
      setDiagnostics(
        view.state,
        range && diagnostic
          ? [{ ...range, severity: "error", message: diagnostic.message }]
          : [],
      ),
    );
  }, [diagnostic, value]);

  useEffect(() => {
    if (!locate) return;
    const view = editor.current;
    if (!view) return;
    view.dispatch({
      selection: { anchor: locate.from, head: locate.to },
      scrollIntoView: true,
    });
    view.focus();
  }, [locate]);

  return <div className="source-editor" ref={parent} />;
}
