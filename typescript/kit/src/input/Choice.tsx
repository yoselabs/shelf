import { Toggle } from "@base-ui/react/toggle";
import { ToggleGroup } from "@base-ui/react/toggle-group";
import "../kit.css";

export interface ChoiceProps<T extends string> {
  label: string;
  options: { id: T; label: string }[];
  value: T;
  onChange: (id: T) => void;
}

export function Choice<T extends string>({ label, options, value, onChange }: ChoiceProps<T>) {
  const known = new Map(options.map((o) => [o.id as string, o.id]));
  return (
    <ToggleGroup
      className="k-choice"
      aria-label={label}
      value={[value]}
      onValueChange={(next) => {
        const picked = known.get(String(next[0] ?? ""));
        if (picked !== undefined) {
          onChange(picked);
        }
      }}
    >
      {options.map((o) => (
        <Toggle key={o.id} value={o.id} className="k-choice-item">
          {o.label}
        </Toggle>
      ))}
    </ToggleGroup>
  );
}
