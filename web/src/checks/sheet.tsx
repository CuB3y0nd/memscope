import { X } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";

/** A modal editor with a visible close action and the same guard for Escape. */
export function CheckSheet({
  title,
  closeLabel,
  close,
  busy = false,
  children,
}: {
  title: string;
  closeLabel: string;
  close: () => void;
  busy?: boolean;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      className="fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-none w-full max-w-2xl border-l border-rule bg-surface p-0 shadow-xl backdrop:bg-ink/25"
      aria-label={title}
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) close();
      }}
    >
      <header className="sticky top-0 z-10 flex items-center justify-between border-b border-rule bg-surface px-5 py-4">
        <h2 className="text-xl font-semibold">{title}</h2>
        <button
          type="button"
          className="button quiet icon-button"
          aria-label={closeLabel}
          disabled={busy}
          onClick={close}
        >
          <X aria-hidden="true" size={19} />
        </button>
      </header>
      {children}
    </dialog>
  );
}
