import * as Primitive from "@radix-ui/react-checkbox";
import { Check } from "lucide-react";

/** Render a boolean form control within its visible label. */
export function Checkbox({
  checked,
  onCheckedChange,
  disabled,
}: {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <Primitive.Root
      className="choice-indicator checkbox"
      checked={checked}
      disabled={disabled}
      onCheckedChange={(value) => {
        onCheckedChange(value === true);
      }}
    >
      <Primitive.Indicator>
        <Check size={12} strokeWidth={2.5} aria-hidden="true" />
      </Primitive.Indicator>
    </Primitive.Root>
  );
}
