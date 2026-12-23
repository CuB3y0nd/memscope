import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { useRef, type ReactNode } from "react";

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
  const returnFocus = useRef<HTMLElement>(null);
  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open && !busy) close();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="sheet-overlay" />
        <Dialog.Content
          className="sheet"
          aria-describedby={undefined}
          onPointerDownOutside={(event) => {
            event.preventDefault();
          }}
          onEscapeKeyDown={(event) => {
            if (busy) event.preventDefault();
          }}
          onOpenAutoFocus={() => {
            const previous = document.activeElement;
            if (previous instanceof HTMLElement) returnFocus.current = previous;
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            returnFocus.current?.focus();
          }}
        >
          <header className="sheet-heading">
            <Dialog.Title className="text-lg font-semibold">
              {title}
            </Dialog.Title>
            <Dialog.Close asChild>
              <button
                type="button"
                className="button quiet icon-button"
                aria-label={closeLabel}
                disabled={busy}
              >
                <X aria-hidden="true" size={18} />
              </button>
            </Dialog.Close>
          </header>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
