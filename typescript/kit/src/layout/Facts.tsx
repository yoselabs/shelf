import type { ReactNode } from "react";
import "../kit.css";

export interface FactItem {
  id: string;
  label: ReactNode;
  value: ReactNode;
  note?: ReactNode;
}

export function Facts({ items }: { items: FactItem[] }) {
  return (
    <dl className="k-facts">
      {items.map((f) => (
        <div key={f.id} className="k-fact">
          <dt>{f.label}</dt>
          <dd>
            <span className="k-fact-value">{f.value}</span>
            {f.note ? <span className="k-fact-note">{f.note}</span> : null}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function Fields({ items }: { items: FactItem[] }) {
  return (
    <dl className="k-fields">
      {items.map((f) => (
        <div key={f.id} className="k-field-row">
          <dt>{f.label}</dt>
          <dd>{f.value}</dd>
        </div>
      ))}
    </dl>
  );
}
