import * as RadioGroup from "@radix-ui/react-radio-group";

/** Show the selected member of a Radix radio group inside its row label. */
export function Radio({ value }: { value: string }) {
  return (
    <RadioGroup.Item className="choice-indicator radio" value={value}>
      <RadioGroup.Indicator />
    </RadioGroup.Item>
  );
}
