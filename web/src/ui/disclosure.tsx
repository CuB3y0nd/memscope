import * as Collapsible from "@radix-ui/react-collapsible";
import { ChevronRight } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";

/** Reveal optional evidence on demand with a consistently styled trigger. */
export function Disclosure({
  label,
  children,
  triggerClassName,
  ...root
}: ComponentProps<typeof Collapsible.Root> & {
  label: ReactNode;
  triggerClassName?: string;
}) {
  return (
    <Collapsible.Root {...root}>
      <Collapsible.Trigger
        className={`disclosure-trigger${triggerClassName ? ` ${triggerClassName}` : ""}`}
      >
        <ChevronRight size={15} aria-hidden="true" />
        <span>{label}</span>
      </Collapsible.Trigger>
      <Collapsible.Content className="disclosure-content">
        {children}
      </Collapsible.Content>
    </Collapsible.Root>
  );
}
