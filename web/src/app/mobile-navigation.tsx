import * as Dialog from "@radix-ui/react-dialog";
import { Menu, X } from "lucide-react";
import { useState, type ReactNode } from "react";

/** Open navigation by the bottom button and dismiss it after a destination is chosen. */
export default function MobileNavigation({
  links,
}: {
  links: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger asChild>
        <button
          type="button"
          className="button mobile-nav-trigger"
          aria-label="Open navigation menu"
        >
          <Menu size={18} aria-hidden="true" /> Menu
        </button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="mobile-nav-overlay" />
        <Dialog.Content
          className="mobile-nav-panel"
          aria-describedby={undefined}
        >
          <div className="mobile-nav-heading">
            <Dialog.Title>Menu</Dialog.Title>
            <Dialog.Close asChild>
              <button
                type="button"
                className="button quiet icon-button"
                aria-label="Close navigation"
              >
                <X size={18} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </div>
          {links(() => {
            setOpen(false);
          })}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
