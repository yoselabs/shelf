import { Radio } from "@base-ui/react/radio";
import { RadioGroup } from "@base-ui/react/radio-group";
import type { ReactNode } from "react";
import "../kit.css";

export interface RadioOption {
  id: string;
  label: ReactNode;
  about?: ReactNode;
}

export interface RadioListProps {
  label: string;
  options: RadioOption[];
  value: string | null;
  disabled?: boolean;
  onChange: (id: string) => void;
}

export function RadioList({ label, options, value, disabled = false, onChange }: RadioListProps) {
  return (
    <RadioGroup className="k-radios" aria-label={label} value={value} disabled={disabled} onValueChange={(v) => onChange(String(v))}>
      {options.map((o) => (
        <Radio.Root key={o.id} value={o.id} className="k-radio-row">
          <span className="k-radio">
            <Radio.Indicator className="k-radio-dot" />
          </span>
          <span className="k-radio-words">
            <span className="k-radio-label" dir="auto">
              {o.label}
            </span>
            {o.about ? <span className="k-radio-about">{o.about}</span> : null}
          </span>
        </Radio.Root>
      ))}
    </RadioGroup>
  );
}
