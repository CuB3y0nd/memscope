import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { useRef, type ReactNode } from "react";

/** Present check work in a centered dialog or a sheet beside the underlying evidence. */
export function CheckDialog({
  title,
  closeLabel,
  close,
  busy = false,
  centered = false,
  headingControl,
  children,
}: {
  title: string;
  closeLabel: string;
  close: () => void;
  busy?: boolean;
  centered?: boolean;
  headingControl?: ReactNode;
  children: ReactNode;
}) {
  const returnFocus = useRef<HTMLElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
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
          className={centered ? "check-modal" : "sheet"}
          aria-describedby={undefined}
          onPointerDownOutside={(event) => {
            event.preventDefault();
          }}
          onEscapeKeyDown={(event) => {
            if (busy) event.preventDefault();
          }}
          onOpenAutoFocus={(event) => {
            const previous = document.activeElement;
            if (previous instanceof HTMLElement) returnFocus.current = previous;
            if (centered && heading.current) {
              event.preventDefault();
              heading.current.focus();
            }
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            returnFocus.current?.focus();
          }}
        >
          <header
            className={
              headingControl
                ? "sheet-heading check-modal-heading"
                : "sheet-heading"
            }
          >
            <Dialog.Title
              ref={heading}
              tabIndex={-1}
              className="text-lg font-semibold"
            >
              {title}
            </Dialog.Title>
            {headingControl}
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
