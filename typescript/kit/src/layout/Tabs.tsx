import { Tabs as Base } from "@base-ui/react/tabs";
import type { ReactNode } from "react";
import "../kit.css";

export interface TabItem {
  id: string;
  label: string;
  count?: number | undefined;
}

export interface TabsProps {
  label: string;
  items: TabItem[];
  value: string;
  onChange: (id: string) => void;
  children?: ReactNode;
}

export function Tabs({ label, items, value, onChange, children }: TabsProps) {
  return (
    <Base.Root className="k-root k-tabs" value={value} onValueChange={(v) => onChange(String(v))}>
      <Base.List className="k-tab-list" aria-label={label}>
        {items.map((t) => (
          <Base.Tab key={t.id} value={t.id} className="k-tab">
            {t.label}
            {t.count ? <span className="k-tab-count">{t.count}</span> : null}
          </Base.Tab>
        ))}
      </Base.List>
      {children}
    </Base.Root>
  );
}
