import * as Select from "@radix-ui/react-select";
import { Check, ChevronDown, ChevronUp } from "lucide-react";
import type { ReactNode } from "react";

type Option = { value: string; label: string; disabled?: boolean };

/** Select a controlled value, including an empty value for an unrestricted filter. */
export function SelectField({
  value,
  onValueChange,
  options,
  label,
  icon,
  disabled,
}: {
  value: string;
  onValueChange: (value: string) => void;
  options: readonly Option[];
  label: string;
  icon?: ReactNode;
  disabled?: boolean | undefined;
}) {
  // Radix reserves the empty string for clearing a selection.
  const prefix = "option:";
  return (
    <Select.Root
      value={prefix + value}
      onValueChange={(next) => {
        onValueChange(next.slice(prefix.length));
      }}
      disabled={disabled}
    >
      <Select.Trigger className="select-trigger" aria-label={label}>
        {icon}
        <span className="select-value">
          <Select.Value />
        </span>
        <Select.Icon asChild>
          <ChevronDown size={14} aria-hidden="true" />
        </Select.Icon>
      </Select.Trigger>
      <Select.Portal>
        <Select.Content
          className="select-menu"
          position="popper"
          align="start"
          sideOffset={5}
          collisionPadding={12}
        >
          <Select.ScrollUpButton className="select-scroll">
            <ChevronUp size={14} aria-hidden="true" />
          </Select.ScrollUpButton>
          <Select.Viewport className="select-options">
            {options.map((option) => (
              <Select.Item
                className="select-option"
                key={option.value}
                value={prefix + option.value}
                disabled={option.disabled}
              >
                <Select.ItemText>{option.label}</Select.ItemText>
                <Select.ItemIndicator>
                  <Check size={14} aria-hidden="true" />
                </Select.ItemIndicator>
              </Select.Item>
            ))}
          </Select.Viewport>
          <Select.ScrollDownButton className="select-scroll">
            <ChevronDown size={14} aria-hidden="true" />
          </Select.ScrollDownButton>
        </Select.Content>
      </Select.Portal>
    </Select.Root>
  );
}
